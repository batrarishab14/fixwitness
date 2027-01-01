"""check_edit: the one call an AI coding agent makes after editing data code.

It takes only the edited path. The old version comes from git (or `before`), the input schema is found
next to the file, and the answer is one of three words:

  SAME        no difference on the generated inputs (or the two queries reduce to the same statement)
  DIFFERS     the smallest input where the outputs differ, with both outputs
  UNVERIFIED  nothing was compared; `reason` says why and `fix` says what would make it work

SQL written for Postgres or Databricks/Spark runs on that engine (a throwaway local Postgres, a local Spark); other SQL
goes through the same path as `verify` (DuckDB, behind the dialect gate). SQL inside a Python file (Airflow operators,
hooks) is checked by fixwitness.embedded; other Python goes to the equivalence engine's adapters (pandas ...). SAME is evidence on generated inputs unless `proved` is true;
it is never a formal proof of equivalence on all inputs.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import re
import subprocess
from pathlib import Path

SCHEMA_COMMENT = re.compile(r"^\s*--\s*schema-file\s*:\s*(\S+)\s*$", re.IGNORECASE)
_JINJA = re.compile(r"\{\{|\{%|\{#")


def _git_show(path: Path, base: str) -> str | None:
    try:
        root = subprocess.run(["git", "-C", str(path.resolve().parent), "rev-parse", "--show-toplevel"],
                              capture_output=True, text=True, check=True).stdout.strip()
        rel = path.resolve().relative_to(Path(root).resolve()).as_posix()
        out = subprocess.run(["git", "-C", root, "show", f"{base}:{rel}"], capture_output=True, check=True)
        return out.stdout.decode("utf-8")
    except (subprocess.CalledProcessError, ValueError, OSError, UnicodeDecodeError):
        return None


def _git_root(path: Path) -> Path | None:
    try:
        return Path(subprocess.run(["git", "-C", str(path.resolve().parent), "rev-parse", "--show-toplevel"],
                                   capture_output=True, text=True, check=True).stdout.strip()).resolve()
    except (subprocess.CalledProcessError, OSError):
        return None


def find_schema_file(sql_path: Path) -> Path | None:
    """`-- schema-file: PATH` comment, then `<stem>.schema.sql` / `<stem>.schema.json`, then `schema.sql` or
    `schema.json` in the file's folder and its parents up to the git root."""
    try:
        head = sql_path.read_text(encoding="utf-8").splitlines()[:30]
    except (OSError, UnicodeDecodeError):
        head = []
    for line in head:
        m = SCHEMA_COMMENT.match(line)
        if m:
            p = (sql_path.parent / m.group(1)).resolve()
            return p if p.is_file() else None
    here = sql_path.resolve().parent
    root = _git_root(sql_path)
    for name in (f"{sql_path.stem}.schema.sql", f"{sql_path.stem}.schema.json"):
        if (here / name).is_file():
            return here / name
    d = here
    while True:
        for name in ("schema.sql", "schema.json"):
            if (d / name).is_file():
                return d / name
        if d == root or d.parent == d:
            return None
        d = d.parent


def _result(status: str, **kw) -> dict:
    return {"status": status, **kw}


_ENGINE_DIALECTS = {"postgres": "postgres", "postgresql": "postgres", "databricks": "databricks", "spark": "spark",
                    "sparksql": "spark"}
_GUESSED = "schema GUESSED from how columns are used (add a schema.sql to be exact)"


def normal_dialect(dialect: str | None) -> str | None:
    d = (dialect or "").strip().lower()
    return _ENGINE_DIALECTS.get(d, d) or None


def resolve_dialect(dialect: str | None, texts: list[str], path: Path) -> tuple[str | None, str | None]:
    """(dialect, note). Without --dialect, SQL that only Databricks has, or a dbt project whose profile is Postgres or
    Databricks/Spark, goes to that engine. Detection only ever moves a check to a real engine, never to a translation."""
    if dialect:
        return normal_dialect(dialect), None
    from fixwitness.dialect import detect_from_sql, profile_adapter
    found, why = detect_from_sql(texts)
    if found == "databricks":
        return found, f"dialect databricks: {why}"
    for d in path.resolve().parents:
        project = d / "dbt_project.yml"
        if project.is_file():
            try:
                m = re.search(r"^profile\s*:\s*['\"]?([\w.-]+)", project.read_text(encoding="utf-8"), re.M)
                adapter, where = profile_adapter(m.group(1) if m else None, [d])
            except (OSError, UnicodeDecodeError):
                break
            if adapter in _ENGINE_DIALECTS:
                return _ENGINE_DIALECTS[adapter], f"dialect {_ENGINE_DIALECTS[adapter]}: {where}"
            break
    return None, None


def engine_missing(dialect: str | None) -> tuple[str, str] | None:
    """(reason, fix) when the engine this dialect has to run on cannot run here. There is no fall back to DuckDB."""
    if dialect == "postgres":
        from fixwitness import pglocal
        fix = "install PostgreSQL (initdb and pg_ctl) and `pip install 'psycopg[binary]'`"
        try:
            import psycopg  # noqa: F401
            pglocal.find_bin()
        except ImportError as exc:
            return f"Postgres SQL is only checked on a real Postgres, and psycopg is not installed ({exc})", fix
        except pglocal.Unavailable as exc:
            return f"Postgres SQL is only checked on a real Postgres: {exc}", fix
    if dialect in ("databricks", "spark"):
        from fixwitness import sparkrun
        why = sparkrun.unavailable_reason()
        if why:
            return f"{dialect} SQL is only checked on a real local Spark: {why}", "`pip install pyspark` and install Java 17 or later"
    return None


def compare_sql(old_sql: str, new_sql: str, schema_text: str | None, dialect: str | None, ordered: bool,
                max_cases: int, seed: int) -> tuple[dict, dict | None]:
    """(result, record). The record is returned only when `sql-equiv --replay` can re-run it (a DuckDB check)."""
    dialect = normal_dialect(dialect)
    missing = engine_missing(dialect)
    if missing:
        return _result("UNVERIFIED", reason=missing[0], fix=missing[1]), None
    native = dialect in ("postgres", "databricks", "spark")
    try:
        if dialect == "postgres":
            from fixwitness.pgverify import verify_postgres
            rec = verify_postgres(old_sql, new_sql, schema_text, max_cases, seed, ordered)
        elif native:
            from fixwitness.sparkverify import verify_spark
            rec = verify_spark(old_sql, new_sql, schema_text, max_cases, seed, ordered)
        else:
            from fixwitness.standalone import verify_sql   # the same gates as `verify`
            rec = verify_sql(old_sql, new_sql, schema_text, dialect, max_cases, seed, ordered)
    except Exception as exc:
        return _result("UNVERIFIED", reason=f"the check failed: {type(exc).__name__}: {exc}",
                       fix="run `fixwitness verify` on the two files for details"), None
    status, detail = rec.get("status"), str(rec.get("detail", ""))
    record = rec if not native and rec.get("format") else None
    extra = {"engine": rec["engine"]} if rec.get("engine") else {}
    if status == "PASS":
        proved = bool(rec.get("static"))
        evidence = ("proved by static rewrite rules" if proved else
                    f"sampled on generated inputs{' on ' + rec['engine'] if rec.get('engine') else ''}")
        out = _result("SAME", reason=detail, proved=proved, inputs=rec.get("inputs_run", 0), evidence=evidence, **extra)
        if rec.get("caveat"):
            out["caveat"] = rec["caveat"]
            out["assumed_constraints"] = list(rec.get("assumed_constraints") or [])
        gaps = (rec.get("coverage") or {}).get("gaps") or []
        if gaps:
            out["coverage_gaps"] = [str(g) if not isinstance(g, dict) else g.get("message") or g.get("detail") or str(g)
                                    for g in gaps][:5]
        return out, record
    # column types that were guessed can make a query fail where the real one would not (as pgverify treats it)
    guessed_failure = not schema_text and detail.startswith("the ") and "query fails on this input" in detail
    if status in ("FAIL_DIVERGENCE", "ORDER_DIVERGENCE") and not guessed_failure:
        ce = rec.get("counterexample") or rec.get("order_divergence") or {}
        why = "the same rows come back in a different order" if status == "ORDER_DIVERGENCE" else ce.get("why") or detail
        return _result("DIFFERS", reason=why, input_tables=ce.get("tables", {}), old_result=ce.get("old_result", ""),
                       new_result=ce.get("new_result", ""), inputs=rec.get("inputs_run", 0), **extra), record
    if guessed_failure:
        detail += "; with guessed column types this may not be real (pass --schema)"
    fix = ("add CREATE TABLE statements for every table the query reads (schema.sql, or pass schema=)"
           if status == "NEEDS_SCHEMA" or not schema_text else
           "make sure the schema lists every table and column the query reads")
    return _result("UNVERIFIED", reason=detail or "the engine returned no verdict", fix=fix, **extra), record


def read_versions(path: Path, base: str, before: str | None) -> tuple[str | None, str | None, dict | None]:
    """(old, new, None), or (None, None, UNVERIFIED result)."""
    try:
        new = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return None, None, _result("UNVERIFIED", reason=f"cannot read {path}: {exc}", fix="pass a UTF-8 text file")
    if before:
        try:
            old = Path(before).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            return None, None, _result("UNVERIFIED", reason=f"cannot read the old version: {exc}", fix="check --before")
    else:
        old = _git_show(path, base)
        if old is None:
            return None, None, _result("UNVERIFIED", reason=f"{path} has no version at {base} in git (new file or not a repository)",
                                       fix="commit the old version first, or pass --before OLD")
    return old, new, None


def _check_sql(path: Path, base: str, before: str | None, schema: str | None, dialect: str | None, ordered: bool,
               max_cases: int, seed: int) -> dict:
    from fixwitness import sqlequiv
    old_sql, new_sql, problem = read_versions(path, base, before)
    if problem:
        return problem
    if old_sql.strip() == new_sql.strip():
        return _result("SAME", reason="the file is unchanged against " + (before or base), proved=True, inputs=0,
                       evidence="identical text")
    if _JINJA.search(old_sql) or _JINJA.search(new_sql):
        return _result("UNVERIFIED", reason="the model contains Jinja ({{ ref() }} or {% %}) and cannot be run as raw SQL",
                       fix="check the compiled SQL: `dbt compile`, then pass target/compiled/... as the path "
                           "(and the old compiled file as --before)")
    dialect, dialect_note = resolve_dialect(dialect, [old_sql, new_sql], path)
    schema_path = Path(schema) if schema else find_schema_file(path)
    schema_text = None
    if schema_path:
        try:
            schema_text = schema_path.read_text(encoding="utf-8")
            tables = sqlequiv.parse_schema(schema_text, dialect)
        except Exception as exc:
            return _result("UNVERIFIED", reason=f"could not read the schema {schema_path}: {exc}",
                           fix="give CREATE TABLE statements or JSON {table: {column: type}}")
        if not tables:
            return _result("UNVERIFIED", reason=f"the schema file {schema_path} defines no tables",
                           fix="add CREATE TABLE statements for every table the query reads")
    res, record = compare_sql(old_sql, new_sql, schema_text, dialect, ordered, max_cases, seed)
    res["schema_note"] = f"schema from {schema_path}" if schema_path else _GUESSED
    if dialect_note:
        res["dialect_note"] = dialect_note
    if record is not None:
        res["record"] = record
    return res


def _check_python(target: str, p: Path, base: str, before: str | None, schema: str | None, dialect: str | None,
                  ordered: bool, max_cases: int, seed: int) -> dict:
    """SQL inside the file first (fixwitness.embedded); a file without SQL, or whose SQL did not change, also goes to the
    pandas/Polars adapters. A file that builds SQL is never SAME on the strength of the adapters: they did not run it."""
    from fixwitness import embedded
    old, new, problem = read_versions(p, base, before)
    if problem:
        return _check_equiv(Path(target), base, before, schema, ordered) if schema else problem
    schema_path = Path(schema) if schema and Path(schema).is_file() else find_schema_file(p) if not schema else None
    try:
        schema_text = schema_path.read_text(encoding="utf-8") if schema_path else None
        sql = embedded.check_py(old, new, normal_dialect(dialect), schema_text, max_cases, seed)
    except Exception as exc:
        return _result("UNVERIFIED", reason=f"the check of the SQL in this file failed: {type(exc).__name__}: {exc}",
                       fix="check the query itself as a .sql file")
    spec = None if schema and Path(schema).is_file() else schema
    if sql is None:
        other = _check_equiv(Path(target), base, before, spec, ordered)
        if other["status"] == "SAME" and (_builds_sql(old) or _builds_sql(new) or _sql_piece_changed(old, new)):
            return _result("UNVERIFIED", reason=_SQL_NOT_RUN, fix="check each query as a .sql file")
        return other
    same_tree = _same_tree(old, new)
    if same_tree and not sql.get("pairs"):
        return _result("SAME", reason="only comments or layout changed: the Python code is the same", proved=True, inputs=0,
                       evidence="identical Python syntax tree")
    extra = {"engine": sql.get("engine", "none"), "pairs": sql.get("pairs", [])}
    if sql["status"] == "SAME":
        return _result("SAME", reason=sql["reason"], proved=False, inputs=sum(r.get("inputs_run", 0) for r in sql["pairs"]),
                       evidence=f"the changed SQL run on {sql.get('engine')} on generated inputs", **extra)
    if sql["status"] == "DIFFERS":
        return _result("DIFFERS", reason=sql["reason"], input_tables=sql.get("input_tables", {}),
                       old_result=sql.get("old_result", ""), new_result=sql.get("new_result", ""), **extra)
    unverified = _result("UNVERIFIED", reason=sql["reason"],
                         fix="pass --dialect and --schema for the SQL, or check each query as a .sql file", **extra)
    if sql.get("pairs"):
        return unverified
    other = _check_equiv(Path(target), base, before, spec, ordered)   # no SQL text changed: the Python around it did
    if other["status"] == "DIFFERS":
        return other
    if other["status"] == "SAME":
        unverified["reason"] = f"{_SQL_NOT_RUN}: {sql['reason']}"
    return unverified


_SQL_NOT_RUN = "the Python function gave the same output, but the file also builds SQL that was not run"


def _strings(source: str) -> list[str]:
    """Every string in the file, docstrings aside."""
    from fixwitness import embedded
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return []
    docs = {id(n.body[0].value) for n in ast.walk(tree)
            if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and n.body
            and isinstance(n.body[0], ast.Expr)}
    return [embedded._const_text(n) for n in ast.walk(tree)
            if isinstance(n, (ast.Constant, ast.JoinedStr)) and id(n) not in docs]


def _builds_sql(source: str) -> bool:
    """Whether the strings of the file read as a SQL statement, whoever runs it. The statement and its table may sit in
    different pieces (`"SELECT id " + "FROM orders"`)."""
    from fixwitness import embedded
    texts = _strings(source)
    return any(embedded._starts_like_sql(t) for t in texts) and \
        any(re.search(r"\b(from|into|set|table)\s+[\w\"`{\[]", t, re.I) for t in texts)


def _sql_piece_changed(old: str, new: str) -> bool:
    """A file with the start of a query (`"SELECT id " + cols + " WHERE ..."`) whose strings changed: the change may be in
    the query, which the DataFrame adapters do not run."""
    a, b = _strings(old), _strings(new)
    return sorted(a) != sorted(b) and any(re.match(r"\s*(select|insert|merge|update|delete|with)\s", t, re.I) for t in a + b)


def _same_tree(old: str, new: str) -> bool:
    try:
        return ast.dump(ast.parse(old)) == ast.dump(ast.parse(new))
    except (SyntaxError, ValueError, RecursionError):
        return False


def _check_equiv(path: Path, base: str, before: str | None, schema: str | None, ordered: bool) -> dict:
    from fixwitness.equiv.engine import EquivError, verify_change
    try:
        res = verify_change(str(path), base, before, schema, None, 3, ordered, None)
    except EquivError as exc:
        return _result("UNVERIFIED", reason=str(exc), fix="check the path and arguments")
    except (KeyboardInterrupt, SystemExit):
        raise
    except BaseException as exc:   # pytest's own outcomes (a fixture called directly) are not Exception subclasses
        return _result("UNVERIFIED", reason=f"calling the code failed: {type(exc).__name__}: {str(exc)[:200]}",
                       fix="check the function can be called outside its framework")
    v = res["verdict"]
    if v == "PASS":
        crashed = res.get("inputs_old_crashed", 0)
        note = (f"; {crashed} more generated inputs were left out because the OLD code crashes on them ({res.get('old_crash_example')})"
                if crashed else "")
        return {**_result("SAME", reason=f"no difference on {res['inputs_checked']} generated inputs{note}",
                          proved=False, inputs=res["inputs_checked"], evidence="sampled on generated inputs"),
                "record": res.get("record")}
    if v == "FAIL":
        ce = res["counterexample"]
        diff = ce["difference"]   # a returned value has no tables of its own: the difference carries both sides
        return {**_result("DIFFERS", reason=diff["detail"], inputs=res["inputs_checked"],
                          input_tables={"input": ce["input"]}, old_result=ce.get("before", diff.get("before")),
                          new_result=ce.get("after", diff.get("after"))),
                "record": res.get("record")}
    return _result("UNVERIFIED", reason=res.get("reason", "nothing could be compared"),
                   fix="pass schema= (for example id=int,name=str) or put `# schema: id=int,name=str` in the file")


VALID_INTENTS = ("preserve", "change")


_MAX_FUNCTIONS = 8


def _each_changed_function(res: dict, p: Path, base: str, schema: str | None, dialect: str | None, ordered: bool,
                           max_cases: int, seed: int, from_tests: str | None, use_tests: bool) -> dict:
    """With no function named: check every function the edit changed. SAME only when all of them are and the edit
    changes nothing else."""
    from fixwitness.equiv import unaffected
    old, new, problem = read_versions(p, base, None)
    if problem:
        return res
    try:
        names, only = unaffected.changed_definitions(old, new)
    except (SyntaxError, ValueError, RecursionError):
        return res
    if not names or len(names) > _MAX_FUNCTIONS:
        return res
    got = {n: check_edit(f"{p}:{n}", base, None, schema, dialect, ordered, max_cases, seed, None,
                         from_tests=from_tests, use_tests=use_tests) for n in names}
    summary = {n: r["status"] for n, r in got.items()}
    for name, r in got.items():
        if r["status"] == "DIFFERS":
            keep = {k: r[k] for k in ("input_tables", "old_result", "new_result") if k in r}
            return _result("DIFFERS", reason=f"{name}: {r['reason']}", functions=summary, **keep)
    if only and all(s == "SAME" for s in summary.values()):
        return _result("SAME", reason=f"every changed function gives the same results: {', '.join(names)}",
                       evidence="each changed function checked", functions=summary)
    why = [f"{n}: {r['reason']}" for n, r in got.items() if r["status"] != "SAME"]
    if not only:
        why.append("the edit also changes code outside these functions")
    return _result("UNVERIFIED", reason="; ".join(why), functions=summary)


def _unaffected(res: dict, path: str, base: str) -> dict:
    """SAME when the edit changes neither the named function nor anything it can reach."""
    from fixwitness.equiv import unaffected
    from fixwitness.equiv.engine import split_target
    file, function = split_target(path)
    why = unaffected.check(file + function, base) if function else None
    if why is None:
        return res
    return _result("SAME", reason=why, evidence="static: nothing it uses changed", static=True)


def _may_use_tests(res: dict, p: Path, function: str, base: str) -> bool:
    """Replaying calls runs the function outside the tests' mocks, so never for one that looks impure."""
    if "impure or nondeterministic" in res.get("reason", ""):
        return False
    old, new, problem = read_versions(p, base, None)
    return not problem and not _looks_impure(old, function) and not _looks_impure(new, function)


def _looks_impure(source: str, function: str) -> bool:
    """check_purity reads module-level functions only, so a method is put at module level first. A method that is not
    found counts as impure."""
    from fixwitness.equiv.fromtests import _find_node
    from fixwitness.equiv.repro import check_purity
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return True
    node = _find_node(tree, function.split("."))
    if node is None:
        return True
    tree.body = [n for n in tree.body if not isinstance(n, ast.ClassDef)
                 and not (isinstance(n, ast.FunctionDef) and n.name == node.name)] + [node]
    return bool(check_purity(ast.unparse(tree), node.name))


def _with_base_tests(res: dict, path: str, base: str) -> dict:
    """_with_tests on the tests as they were at `base`, for a result generated inputs could not reach."""
    if importlib.util.find_spec("pytest") is None:
        return {**res, "reason": f"{res['reason']}; your tests were not tried: pytest is not installed"}
    return _with_tests(res, path, base, "", base_tests=True, timeout=150.0, budget=300.0)


def _with_tests(res: dict, path: str, base: str, tests: str, **limits) -> dict:
    """The verdict from generated inputs, plus the one from the calls the repository's tests make (equiv/fromtests)."""
    from fixwitness.equiv import fromtests
    real = fromtests.check(path, base, tests or None, **limits)
    if real["status"] == "DIFFERS":
        out = _result("DIFFERS", reason=real["reason"], inputs=real["calls"],
                      input_tables={"arguments": real["arguments"]}, old_result=real["old"], new_result=real["new"])
        return out
    if res["status"] == "UNVERIFIED":
        return {**res, "reason": f"{res['reason']}; from your tests: {real['reason']}"}
    return res


def loop_block(res: dict, intent: str | None, expect: str | None = None) -> dict:
    """Build the loop contract block for a check_edit result.

    Note: action 'report_change' reflects the agent's own claim that the diff
    matches the requested change; it is NOT a verified semantic match.
    """
    status = res.get("status", "UNVERIFIED")
    exp = expect.strip() if isinstance(expect, str) else ""
    if intent not in VALID_INTENTS:
        action = "retry"
        next_step = (
            f"unknown intent {intent!r}; use one of: preserve, change "
            "and call check_edit again"
        )
    elif status == "UNVERIFIED":
        action = "stop_and_report"
        fix = res.get("fix") or "inspect the UNVERIFIED reason and fix the inputs"
        next_step = f"edit is unchecked; tell the user it is UNVERIFIED ({fix})"
    elif intent == "preserve":
        if status == "SAME":
            action = "accept"
            next_step = "outputs match on checked inputs; you may accept the edit"
        else:
            action = "retry"
            next_step = (
                "output changed on the input shown; change the edit so old and "
                "new match on it, then call again"
            )
    else:
        if status == "SAME":
            action = "retry"
            next_step = (
                "you said the output should change but no difference was found; "
                "the edit probably does not do what was asked"
            )
        elif not exp:
            action = "retry"
            next_step = (
                "intent is change without a non-blank expect description; "
                "provide expect or revise the edit and call check_edit again"
            )
        else:
            action = "report_change"
            next_step = (
                f"quote the expected change ({exp}) and the input and both "
                "outputs in the final message so the user can confirm"
            )
    block = {"intent": intent, "action": action, "next_step": next_step}
    if expect is not None:
        block["expect"] = expect
    return block


def check_edit(path: str, base: str = "HEAD", before: str | None = None, schema: str | None = None,
               dialect: str | None = None, ordered: bool = False, max_cases: int = 200, seed: int = 1337,
               out_dir: str | None = ".fixwitness",
               intent: str | None = None, expect: str | None = None, from_tests: str | None = None,
               use_tests: bool = False) -> dict:
    """Compare the edited file with its old version. Never raises on bad input; returns UNVERIFIED instead."""
    from fixwitness.equiv.engine import split_target
    p = Path(split_target(path)[0])
    if not p.is_file():
        res = _result("UNVERIFIED", reason=f"{path} is not a file", fix="pass the path of the file you edited")
        if intent is not None:
            res["loop"] = loop_block(res, intent, expect)
        return res
    if p.suffix.lower() == ".sql":
        res = _check_sql(p, base, before, schema, dialect, ordered, max_cases, seed)
    elif p.suffix.lower() == ".py":
        res = _check_python(path, p, base, before, schema, dialect, ordered, max_cases, seed)
        if before is None and res["status"] == "UNVERIFIED" and not split_target(path)[1] and not res.get("pairs"):
            res = _each_changed_function(res, p, base, schema, dialect, ordered, max_cases, seed, from_tests, use_tests)
        if before is None and res["status"] == "UNVERIFIED":
            res = _unaffected(res, path, base)
        if from_tests is not None and before is None and res["status"] != "DIFFERS" and not res.get("static") \
                and "functions" not in res:
            res = _with_tests(res, path, base, from_tests)
        elif use_tests and before is None and res["status"] == "UNVERIFIED" and split_target(path)[1] \
                and _may_use_tests(res, p, split_target(path)[1].lstrip(":"), base):
            res = _with_base_tests(res, path, base)
        elif from_tests is None and before is None and res["status"] == "UNVERIFIED" and ":" in split_target(path)[1]:
            res = {**res, "reason": f"{res['reason']}; --from-tests tries the arguments your repository's tests pass "
                                    "(it runs those tests)"}
    else:
        res = _result("UNVERIFIED", reason=f"no checker for {p.suffix or 'this file type'} files yet (SQL, SQL inside Python "
                      "and pandas/Polars .py are supported)", fix="check the SQL or Python function that produces the data instead")
    res["path"] = str(path)
    res["base"] = before or base
    if out_dir and res.get("record") is not None:
        d = Path(out_dir)
        d.mkdir(parents=True, exist_ok=True)
        kind = "sql-equiv" if p.suffix.lower() == ".sql" else "equiv"
        rp = d / f"check-edit-{kind}.json"
        from fixwitness.proofenvelope import add
        rp.write_text(json.dumps(add(res["record"], proof_path=rp), indent=2, default=repr), encoding="utf-8")
        res["record_path"] = str(rp)
        res["replay"] = ("fixwitness sql-equiv --replay " if kind == "sql-equiv" else "fixwitness equiv --replay ") + str(rp)
    res.pop("record", None)
    from fixwitness.proofenvelope import add
    out = add(res, target=str(path), replay_cmd=res.get("replay", ""))
    if intent is not None:   # added after the envelope so the proof digest does not depend on how the caller asked
        out["loop"] = loop_block(res, intent, expect)
    return out


def render(res: dict) -> str:
    """Short text for an agent or a person."""
    s = res["status"]
    lines = []
    if s == "SAME":
        how = res.get("evidence", "")
        lines.append(f"SAME: {res['path']} behaves like {res['base']} ({how}"
                     + (f", {res['inputs']} inputs" if res.get("inputs") else "") + ").")
        lines.append(res["reason"] + "." if res.get("static") else
                     "This is " + ("a static proof that the two queries reduce to one statement." if res.get("proved")
                                   else "evidence on generated inputs, not a formal proof."))
        if "left out" in res.get("reason", ""):
            lines.append("Note: " + res["reason"] + ". Only the inputs the old code can run were compared.")
        if res.get("schema_note", "").startswith("schema GUESSED"):
            lines.append("Warning: " + res["schema_note"] + ".")
        if res.get("caveat"):
            lines.append("CAVEAT: " + res["caveat"] + ". If the real table does not enforce these constraints, treat this as a failure.")
        for g in res.get("coverage_gaps", []):
            lines.append(f"Not exercised: {g}")
    elif s == "DIFFERS":
        lines.append(f"DIFFERS: {res['path']} does not behave like {res['base']}.")
        lines.append(f"Why: {res['reason']}")
        for t, text in res.get("input_tables", {}).items():
            body = text if isinstance(text, str) else "\n".join(map(str, [text["columns"], *text["rows"]]))
            lines.append(f"Smallest input, table {t}:\n" + "\n".join("  " + l for l in body.strip().splitlines()))
        for key, label in (("old_result", "Old result"), ("new_result", "New result")):
            v = res.get(key)
            if v is None:   # a returned value: the reason line already shows both sides
                continue
            body = v if isinstance(v, str) else json.dumps(v, default=repr)
            lines.append(f"{label}:\n" + "\n".join("  " + l for l in body.strip().splitlines()))
        lines.append("Do not ship this edit unless the request explicitly asked for this change in output. "
                     "If you keep it, say in your final message exactly what changed (the input above and the two outputs), "
                     "otherwise fix the edit and call check_edit again.")
    else:
        lines.append(f"UNVERIFIED: {res['reason']}")
        if res.get("fix"):
            lines.append(f"Fix: {res['fix']}")
        lines.append("Nothing was compared, so do not treat this as a pass.")
    if res.get("replay"):
        lines.append(f"Replay: {res['replay']}")
    if isinstance(res.get("loop"), dict):
        loop = res["loop"]
        lines.append(f"Next ({loop.get('action')}): {loop.get('next_step')}")
    return "\n".join(lines)
