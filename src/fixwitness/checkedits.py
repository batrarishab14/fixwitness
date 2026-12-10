"""check_edits: check a whole multi-file edit, and what it does to the models that read the edited ones.

`check_edit` compares one file against its old version and treats its inputs as fixed. A real edit (an AI agent, a
refactor prompt) touches several files, and a change in one model reaches every model that reads it. Here the SQL
files of a git project are treated as models named by file stem. For every edited model, and every model downstream
of an edit, the project models are inlined (old versions for the old side, new versions for the new side) down to the
base tables and the sql-equiv engine compares the two. Per model: DIFFERS, SAME or UNVERIFIED.

SAME is evidence on generated inputs unless the two reduce to the same statement. dbt Jinja is not read (compile first).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from fixwitness import checkedit

_SKIP_DIRS = {".git", "target", "dbt_packages", "node_modules", ".fixwitness", ".venv", "venv", "__pycache__"}
MAX_DEPTH = 6


def _git(root: Path, *args: str) -> str | None:
    try:
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True).stdout
    except (subprocess.CalledProcessError, OSError):
        return None


def _is_schema_file(p: Path) -> bool:
    return p.stem == "schema" or p.stem.endswith(".schema")


def _models(root: Path) -> tuple[dict[str, Path], list[str]]:
    out: dict[str, Path] = {}
    dup: set[str] = set()
    for p in sorted(root.rglob("*.sql")):
        if _SKIP_DIRS & set(p.relative_to(root).parts) or _is_schema_file(p):
            continue
        k = p.stem.lower()
        if k in out:
            dup.add(k)
        out[k] = p
    for k in dup:
        out.pop(k, None)
    return out, sorted(dup)


def changed_files(root: Path, base: str) -> dict[str, str]:
    """relative path -> 'M' | 'A' | 'D' for .sql and .py files changed against `base` (including untracked)."""
    res: dict[str, str] = {}
    diff = _git(root, "diff", "--name-status", "--no-renames", base, "--")
    for line in (diff or "").splitlines():
        st, _, path = line.partition("\t")
        res[path] = st[:1]
    for path in (_git(root, "ls-files", "-o", "--exclude-standard") or "").splitlines():
        res[path] = "A"
    return {p: s for p, s in res.items() if p.endswith((".sql", ".py")) and not _SKIP_DIRS & set(Path(p).parts)}


def _visible_ctes(table) -> set[str]:
    """Names of the CTEs a table reference can see (non-recursive WITH: a CTE sees only the ones before it).
    `with orders as (select * from orders)` therefore reads the model `orders`, as dbt projects often write it."""
    from sqlglot import exp
    vis: set[str] = set()
    node, child = table.parent, table
    while node is not None:
        w = node.args.get("with_") or node.args.get("with")
        if isinstance(w, exp.With):
            ctes = list(w.expressions)
            inside = next((i for i, c in enumerate(ctes) if c is child or any(a is c for a in _ancestors(table))), None)
            upto = ctes if inside is None else ctes[:inside]
            vis |= {c.alias_or_name.lower() for c in upto}
        child, node = node, node.parent
    return vis


def _ancestors(node):
    node = node.parent
    while node is not None:
        yield node
        node = node.parent


def _reads(sql: str, dialect: str | None) -> set[str]:
    """Lower-cased names of the tables a query reads, CTE names excluded where a CTE is really visible."""
    import sqlglot
    from sqlglot import exp
    try:
        tree = sqlglot.parse_one(sql.strip().rstrip(";"), read=dialect or "duckdb")
    except Exception:
        return set()
    return {t.name.lower() for t in tree.find_all(exp.Table) if t.name and t.name.lower() not in _visible_ctes(t)}


def _inline(sql: str, models: dict[str, str], dialect: str | None, seen: tuple = ()) -> str:
    """Replace every table that is a project model by that model's query, recursively."""
    import sqlglot
    from sqlglot import exp
    if len(seen) > MAX_DEPTH:
        raise ValueError("models nested deeper than %d (cycle?)" % MAX_DEPTH)
    dialect = dialect or "duckdb"  # the checks run on DuckDB; the generic writer breaks e.g. CURRENT_TIMESTAMP
    tree = sqlglot.parse_one(sql.strip().rstrip(";"), read=dialect)
    for t in list(tree.find_all(exp.Table)):
        n = t.name.lower()
        if n in models and n not in _visible_ctes(t):
            if n in seen:
                raise ValueError(f"models read each other in a cycle at {n}")
            inner = sqlglot.parse_one(_inline(models[n], models, dialect, seen + (n,)), read=dialect)
            alias = t.alias or t.name
            t.replace(exp.Subquery(this=inner, alias=exp.TableAlias(this=exp.to_identifier(alias))))
    return tree.sql(dialect=dialect)


def _base_tables(sql: str, dialect: str | None) -> set[str]:
    return _reads(sql, dialect)


def _compare(name: str, old_sql: str, new_sql: str, schemas: dict, dialect: str | None, ordered: bool,
             max_cases: int, seed: int) -> dict:
    from fixwitness import sqlequiv
    need = _base_tables(old_sql, dialect) | _base_tables(new_sql, dialect)
    have = {t.lower(): t for t in schemas}
    missing = sorted(t for t in need if t not in have)
    if missing:
        return {"status": "UNVERIFIED", "reason": "no schema for base table(s) " + ", ".join(missing),
                "fix": "add CREATE TABLE statements for them to a schema.sql in the project (or next to the model)"}
    schema = {have[t]: schemas[have[t]] for t in sorted(need)}
    try:
        rec = sqlequiv.check_equivalence(old_sql, new_sql, schema, dialect, dialect, max_cases, seed, ordered)
    except Exception as exc:
        return {"status": "UNVERIFIED", "reason": f"the check failed: {type(exc).__name__}: {exc}", "fix": "run `fixwitness sql-equiv` on the pair"}
    v = rec["verdict"]
    if v == "equivalent":
        proved = bool(rec.get("static"))
        return {"status": "SAME", "proved": proved, "inputs": rec.get("inputs_run", 0),
                "evidence": "proved by static rewrite rules" if proved else "sampled on generated inputs", "record": rec}
    if v == "review":
        return {"status": "REVIEW", "reason": rec.get("detail", ""), "inputs": rec.get("inputs_run", 0),
                "fix": "give rows that exercise the query, or read the change by hand; do not report it as safe"}
    if v == "different":
        ce = rec["counterexample"]
        return {"status": "DIFFERS", "reason": ce["why"], "input_tables": ce["tables"], "old_result": ce["old_result"],
                "new_result": ce["new_result"], "inputs": rec.get("inputs_run", 0), "record": rec}
    return {"status": "UNVERIFIED", "reason": rec.get("detail", "the engine returned an error"),
            "fix": "make sure the schema lists every table and column the query reads"}


def _collect_schemas(root: Path, files: list[Path], dialect: str | None) -> tuple[dict, list[str]]:
    from fixwitness import sqlequiv
    schemas: dict = {}
    notes: list[str] = []
    seen: set[Path] = set()
    for f in files:
        sp = checkedit.find_schema_file(f)
        if not sp or sp in seen:
            continue
        seen.add(sp)
        try:
            schemas.update(sqlequiv.parse_schema(sp.read_text(encoding="utf-8"), dialect))
        except Exception as exc:
            notes.append(f"could not read schema {sp}: {exc}")
    return schemas, notes


def check_edits(paths: list[str] | None = None, root: str = ".", base: str = "HEAD", dialect: str | None = None,
                ordered: bool = False, max_cases: int = 200, seed: int = 1337, out_dir: str | None = ".fixwitness") -> dict:
    """Check every changed SQL/Python file and everything downstream of the changed SQL models. Never raises."""
    dialect = dialect or "duckdb"  # checks run on DuckDB; pass dialect= for Snowflake/BigQuery/... SQL
    top = _git(Path(root), "rev-parse", "--show-toplevel")
    if not top:
        return {"status": "UNVERIFIED", "reason": f"{root} is not inside a git repository", "fix": "run it in a git project, or use check_edit with --before",
                "models": [], "not_checked": []}
    rootp = Path(top.strip()).resolve()
    if paths:
        changed = {}
        for p in paths:
            q = Path(p)
            q = (q if q.is_absolute() else Path(root) / q).resolve()
            try:
                rel = q.relative_to(rootp).as_posix()
            except ValueError:
                rel = p
            in_base = _git(rootp, "show", f"{base}:{rel}") is not None
            changed[rel] = ("M" if in_base else "A") if q.exists() else "D"
    else:
        changed = changed_files(rootp, base)
    not_checked: list[str] = []
    results: list[dict] = []
    if not changed:
        return {"status": "SAME", "reason": f"no .sql or .py file changed against {base}", "models": [], "not_checked": [], "base": base}

    models, dups = _models(rootp)
    if dups:
        not_checked.append("models with the same file name in two folders (not told apart): " + ", ".join(dups))
    sql_changed = {Path(p).stem.lower(): (p, s) for p, s in changed.items() if p.endswith(".sql") and not _is_schema_file(Path(p))}
    old_text: dict[str, str] = {}
    new_text: dict[str, str] = {}
    for k, p in models.items():
        try:
            new_text[k] = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if k in sql_changed and sql_changed[k][1] == "A":
            continue
        old_text[k] = new_text[k]
    for k, (p, st) in sql_changed.items():
        if st == "D":
            t = _git(rootp, "show", f"{base}:{p}")
            if t is not None:
                old_text[k] = t
            new_text.pop(k, None)
        elif st == "M":
            t = _git(rootp, "show", f"{base}:{p}")
            if t is None:
                old_text.pop(k, None)
            else:
                old_text[k] = t

    jinja = {k for k in set(old_text) | set(new_text) if checkedit._JINJA.search(old_text.get(k, "")) or checkedit._JINJA.search(new_text.get(k, ""))}
    # who reads whom, on both sides
    def readers(texts: dict[str, str]) -> dict[str, set[str]]:
        out: dict[str, set[str]] = {}
        for k, t in texts.items():
            if k in jinja:
                continue
            for r in _reads(t, dialect):
                if r in texts and r != k:
                    out.setdefault(r, set()).add(k)
        return out
    rd_old, rd_new = readers(old_text), readers(new_text)
    targets: dict[str, str] = {}  # model -> role
    for k in sql_changed:
        if sql_changed[k][1] == "M":
            targets[k] = "edited"
    todo = list(sql_changed)
    seen = set(todo)
    while todo:
        k = todo.pop()
        for r in rd_old.get(k, set()) | rd_new.get(k, set()):
            if r not in seen:
                seen.add(r)
                todo.append(r)
                if r in new_text and r in old_text:
                    targets.setdefault(r, "downstream")
    for k, (p, st) in sql_changed.items():
        if st == "D":
            still = sorted(r for r in rd_new.get(k, set()) | {x for x in rd_old.get(k, set()) if x in new_text})
            results.append({"model": k, "path": p, "role": "deleted", "status": "DIFFERS" if still else "SAME",
                            "reason": ("model deleted but still read by " + ", ".join(still)) if still else "model deleted and nothing reads it"})

    schema_files = [models[k] for k in targets if k in models] + [models[k] for k in new_text if k in models and k in seen]
    schemas, schema_notes = _collect_schemas(rootp, schema_files, dialect)
    not_checked += schema_notes
    for k in sorted(targets):
        p = models[k]
        rel = p.relative_to(rootp).as_posix()
        row = {"model": k, "path": rel, "role": targets[k]}
        if k in jinja or any(r in jinja for r in _reads(new_text.get(k, ""), dialect) | _reads(old_text.get(k, ""), dialect)):
            row.update(status="UNVERIFIED", reason="the model or one it reads contains Jinja ({{ ref() }})",
                       fix="compile the project (`dbt compile`) and run check-edits on target/compiled, or use pipeline-diff on the manifests")
            results.append(row)
            continue
        if k not in old_text:
            row.update(status="UNVERIFIED", reason="no old version of this model (new file)", fix="nothing to compare; check its readers instead")
            results.append(row)
            continue
        try:
            o = _inline(old_text[k], old_text, dialect, (k,))
            n = _inline(new_text[k], new_text, dialect, (k,))
        except Exception as exc:
            row.update(status="UNVERIFIED", reason=f"could not combine the models: {exc}", fix="simplify the SQL or pass the compiled files")
            results.append(row)
            continue
        if " ".join(o.split()) == " ".join(n.split()):
            row.update(status="SAME", reason="identical after combining the models", proved=True, inputs=0, evidence="identical statement")
            results.append(row)
            continue
        res = _compare(k, o, n, schemas, dialect, ordered, max_cases, seed)
        rec = res.pop("record", None)
        row.update(res)
        if rec is not None and res["status"] == "DIFFERS" and out_dir:
            d = Path(out_dir)
            d.mkdir(parents=True, exist_ok=True)
            rp = d / f"check-edits-{k}.json"
            rp.write_text(json.dumps(rec, indent=2, default=repr), encoding="utf-8")
            row["record_path"] = str(rp)
            row["replay"] = f"fixwitness sql-equiv --replay {rp}"
        results.append(row)

    for p, st in sorted(changed.items()):
        if p.endswith(".py"):
            if st == "D":
                continue
            r = checkedit.check_edit(str(rootp / p), base, None, None, dialect, ordered, max_cases, seed, out_dir)
            results.append({"model": Path(p).stem, "path": p, "role": "edited", **{k: v for k, v in r.items() if k not in ("path", "base")}})
    not_checked.append("dbt tests, docs, grants, hooks and anything outside the .sql/.py files")
    not_checked.append("readers outside this repository (dashboards, other projects)")
    if not results:
        return {"status": "SAME", "base": base, "models": [], "not_checked": not_checked,
                "reason": "no edited model has an old version to compare and no existing model is downstream of an edit (new files only)"}
    order = {"DIFFERS": 0, "UNVERIFIED": 1, "REVIEW": 2, "SAME": 3}
    results.sort(key=lambda r: (order.get(r["status"], 4), r["role"] != "edited", r["model"]))
    statuses = {r["status"] for r in results}
    status = ("DIFFERS" if "DIFFERS" in statuses else "UNVERIFIED" if "UNVERIFIED" in statuses or not results
              else "REVIEW" if "REVIEW" in statuses else "SAME")
    return {"status": status, "base": base, "models": results, "not_checked": not_checked}


def render(res: dict) -> str:
    lines = [f"check_edits: {res['status']}"]
    if res.get("reason"):
        lines.append(res["reason"])
        if res.get("fix"):
            lines.append("Fix: " + res["fix"])
    for r in res.get("models", []):
        tag = {"edited": "edited", "downstream": "reads an edited model", "deleted": "deleted"}[r["role"]]
        head = f"- {r['status']}: {r['model']} ({tag}, {r['path']})"
        if r["status"] == "SAME":
            how = r.get("evidence", "")
            lines.append(head + (f" - unchanged output ({how}" + (f", {r['inputs']} inputs" if r.get("inputs") else "") + ")" if how else ""))
        elif r["status"] == "DIFFERS":
            lines.append(head + f" - {r['reason']}")
            for t, text in (r.get("input_tables") or {}).items():
                body = text if isinstance(text, str) else "\n".join(map(str, [text["columns"], *text["rows"]]))
                lines.append(f"    smallest input, table {t}:\n" + "\n".join("      " + l for l in body.strip().splitlines()))
            for key, label in (("old_result", "old result"), ("new_result", "new result")):
                if key in r:
                    v = r[key]
                    body = v if isinstance(v, str) else json.dumps(v, default=repr)
                    lines.append(f"    {label}:\n" + "\n".join("      " + l for l in body.strip().splitlines()))
            if r.get("replay"):
                lines.append("    replay: " + r["replay"])
        else:
            lines.append(head + f" - {r['reason']}" + (f" Fix: {r['fix']}" if r.get("fix") else ""))
    if res["status"] == "DIFFERS":
        lines.append("Do not ship this edit unless the request asked for these output changes. If you keep it, tell the user "
                     "which models change and show the smallest input above; otherwise fix the edit and run check_edits again.")
    elif res["status"] == "UNVERIFIED":
        lines.append("Some models were not compared, so do not treat this as a pass.")
    elif res["status"] == "REVIEW":
        lines.append("Some models agreed only on inputs that left part of the query unexercised (zero rows or an all-NULL column): "
                     "this is not a pass. Read the change or supply rows that exercise it.")
    else:
        lines.append("SAME is evidence on generated inputs, not a formal proof.")
    if res.get("not_checked"):
        lines.append("Not checked: " + "; ".join(res["not_checked"]) + ".")
    return "\n".join(lines)
