"""check_edit: the one call an AI coding agent makes after editing data code.

It takes only the edited path. The old version comes from git (or `before`), the input schema is found
next to the file, and the answer is one of three words:

  SAME        no difference on the generated inputs (or the two queries reduce to the same statement)
  DIFFERS     the smallest input where the outputs differ, with both outputs
  UNVERIFIED  nothing was compared; `reason` says why and `fix` says what would make it work

SQL goes to the sql-equiv engine (several tables, NULL/empty/duplicate-heavy inputs); other files go to the
equivalence engine's adapters (pandas ...). SAME is evidence on generated inputs unless `proved` is true;
it is never a formal proof of equivalence on all inputs.
"""

from __future__ import annotations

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


def _check_sql(path: Path, base: str, before: str | None, schema: str | None, dialect: str | None, ordered: bool,
               max_cases: int, seed: int) -> dict:
    from fixwitness import sqlequiv
    new_sql = path.read_text(encoding="utf-8")
    if before:
        try:
            old_sql = Path(before).read_text(encoding="utf-8")
        except OSError as exc:
            return _result("UNVERIFIED", reason=f"cannot read the old version: {exc}", fix="check --before")
    else:
        old_sql = _git_show(path, base)
        if old_sql is None:
            return _result("UNVERIFIED", reason=f"{path} has no version at {base} in git (new file or not a repository)",
                           fix="commit the old version first, or pass --before OLD.sql")
    if old_sql.strip() == new_sql.strip():
        return _result("SAME", reason="the file is unchanged against " + (before or base), proved=True, inputs=0,
                       evidence="identical text")
    if _JINJA.search(old_sql) or _JINJA.search(new_sql):
        return _result("UNVERIFIED", reason="the model contains Jinja ({{ ref() }} or {% %}) and cannot be run as raw SQL",
                       fix="check the compiled SQL: `dbt compile`, then pass target/compiled/... as the path "
                           "(and the old compiled file as --before)")
    schema_note = None
    schema_path = Path(schema) if schema else find_schema_file(path)
    schema_dict = None
    constraints = None
    if schema_path:
        try:
            schema_dict = sqlequiv.parse_schema(schema_path.read_text(encoding="utf-8"), dialect)
            from fixwitness.constraints import parse_constraints
            constraints = parse_constraints(schema_path.read_text(encoding="utf-8"), dialect) or None
        except Exception as exc:
            return _result("UNVERIFIED", reason=f"could not read the schema {schema_path}: {exc}",
                           fix="give CREATE TABLE statements or JSON {table: {column: type}}")
        if not schema_dict:
            return _result("UNVERIFIED", reason=f"the schema file {schema_path} defines no tables",
                           fix="add CREATE TABLE statements for every table the query reads")
        schema_note = f"schema from {schema_path}"
    else:
        from fixwitness.equiv.sql_adapter import infer_columns, source_tables
        tables = source_tables(new_sql, dialect)
        if len(tables) == 1:
            t = next(iter(tables))
            kinds = infer_columns(new_sql, dialect, t)
            tomap = {"str": "text", "float": "number", "date": "date"}
            schema_dict = {t: {c: tomap.get(k, "text") for c, k in kinds.items()}}
            schema_note = "schema GUESSED from how columns are used (add a schema.sql to be exact)"
        else:
            return _result("UNVERIFIED", reason="no schema found and the query reads " +
                           (f"{len(tables)} tables" if tables else "no table sqlglot could see"),
                           fix=f"add {path.stem}.schema.sql or schema.sql with CREATE TABLE statements "
                               "(or pass schema=)")
    try:
        rec = sqlequiv.check_equivalence(old_sql, new_sql, schema_dict, dialect, dialect, max_cases, seed, ordered, None, True, constraints,
                                       literal_gate=True)
    except Exception as exc:
        return _result("UNVERIFIED", reason=f"the check failed: {type(exc).__name__}: {exc}", fix="run `fixwitness sql-equiv` for details")
    out = {"schema_note": schema_note, "record": rec}
    v = rec["verdict"]
    if v == "equivalent":
        proved = bool(rec.get("static"))
        out.update(_result("SAME", reason=rec.get("detail", ""), proved=proved, inputs=rec.get("inputs_run", 0),
                           evidence="proved by static rewrite rules" if proved else "sampled on generated inputs"))
        if rec.get("caveat"):
            out["caveat"] = rec["caveat"]
            out["assumed_constraints"] = list(rec.get("assumed_constraints") or [])
        gaps = (rec.get("coverage") or {}).get("gaps") or []
        if gaps:
            out["coverage_gaps"] = [str(g) if not isinstance(g, dict) else g.get("message") or g.get("detail") or str(g)
                                    for g in gaps][:5]
    elif v == "different":
        ce = rec["counterexample"]
        out.update(_result("DIFFERS", reason=ce["why"], input_tables=ce["tables"], old_result=ce["old_result"],
                           new_result=ce["new_result"], inputs=rec.get("inputs_run", 0)))
    else:
        out.update(_result("UNVERIFIED", reason=rec.get("detail", "the engine returned an error"),
                           fix="make sure the schema lists every table and column the query reads"))
    return out


def _check_equiv(path: Path, base: str, before: str | None, schema: str | None, ordered: bool) -> dict:
    from fixwitness.equiv.engine import EquivError, verify_change
    try:
        res = verify_change(str(path), base, before, schema, None, 3, ordered, None)
    except EquivError as exc:
        return _result("UNVERIFIED", reason=str(exc), fix="check the path and arguments")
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
        return {**_result("DIFFERS", reason=ce["difference"]["detail"], inputs=res["inputs_checked"],
                          input_tables={"input": ce["input"]}, old_result=ce["before"], new_result=ce["after"]),
                "record": res.get("record")}
    return _result("UNVERIFIED", reason=res.get("reason", "nothing could be compared"),
                   fix="pass schema= (for example id=int,name=str) or put `# schema: id=int,name=str` in the file")


VALID_INTENTS = ("preserve", "change")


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
               intent: str | None = None, expect: str | None = None) -> dict:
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
    else:
        res = _check_equiv(Path(path), base, before, schema, ordered) \
            if p.suffix.lower() == ".py" else _result(
                "UNVERIFIED", reason=f"no checker for {p.suffix or 'this file type'} files yet (SQL and pandas/Polars .py are supported)",
                fix="check the SQL or Python function that produces the data instead")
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
        lines.append("This is " + ("a static proof that the two queries reduce to one statement." if res.get("proved")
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
