"""check_edits: check a whole multi-file edit, and what it does to the models that read the edited ones.

`check_edit` compares one file against its old version and treats its inputs as fixed. A real edit (an AI agent, a
refactor prompt) touches several files, and a change in one model reaches every model that reads it. Here the SQL
files of a git project are treated as models named by file stem. For every edited model, and every model downstream
of an edit, the project models it reads are put in front of it as CTEs (old versions for the old side, new versions for
the new side) down to the base tables, and the two are compared as `check_edit` compares them. Per model: DIFFERS, SAME
or UNVERIFIED.

SAME is evidence on generated inputs unless the two reduce to the same statement. dbt Jinja is not read (compile first).
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from fixwitness import checkedit

_SKIP_DIRS = {".git", "target", "dbt_packages", "node_modules", ".fixwitness", ".venv", "venv", "__pycache__"}
MAX_DEPTH = 30  # real dbt packages chain staging, intermediate and mart models well past 6; cycles are caught by name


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
    """Replace every table that is a project model by that model's query, recursively. It rewrites the SQL, so check_edits
    does not use it (see _combine); dbt-impact and the dbt unit-test writer do."""
    import sqlglot
    from sqlglot import exp
    if len(seen) > MAX_DEPTH:
        raise ValueError("models nested deeper than %d (cycle?)" % MAX_DEPTH)
    dialect = dialect or "duckdb"  # the checks run on DuckDB; the generic writer breaks e.g. CURRENT_TIMESTAMP
    tree = sqlglot.parse_one(sql.strip().rstrip(";"), read=dialect)
    _rename_capturing_ctes(tree, models, dialect)
    for t in list(tree.find_all(exp.Table)):
        n = t.name.lower()
        if n in models and n not in _visible_ctes(t):
            if seen and n == seen[-1]:
                continue   # an incremental model reading itself: its previous table is an input, the same for both sides
            if n in seen:
                raise ValueError(f"models read each other in a cycle at {n}")
            inner = sqlglot.parse_one(_inline(models[n], models, dialect, seen + (n,)), read=dialect)
            alias = t.alias or t.name
            t.replace(exp.Subquery(this=inner, alias=exp.TableAlias(this=exp.to_identifier(alias))))
    return tree.sql(dialect=dialect)


def _rename_capturing_ctes(tree, models: dict[str, str], dialect: str | None) -> None:
    """Rename a CTE whose name is also a table that an inlined model reads. dbt projects often write
    `with carriers as (select * from {{ ref('stg_carriers') }})` while stg_carriers reads a source called `carriers`:
    inlined as written, the source read would bind to the CTE."""
    from sqlglot import exp
    below, todo, done = set(), [t.name.lower() for t in tree.find_all(exp.Table) if t.name.lower() not in _visible_ctes(t)], set()
    while todo:
        m = todo.pop()
        if m in models and m not in done:
            done.add(m)
            read = {r.lower() for r in _reads(models[m], dialect)}
            below |= read
            todo += read
    clashing = [c for c in tree.find_all(exp.CTE) if c.alias_or_name.lower() in below]
    if not clashing:
        return
    taken = below | {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)} | {t.name.lower() for t in tree.find_all(exp.Table)}
    for cte in clashing:
        old = cte.alias_or_name
        new, i = f"{old}_cte", 1
        while new.lower() in taken:
            new, i = f"{old}_cte{i}", i + 1
        taken.add(new.lower())
        # the references that read this CTE: named like it, unqualified, and seeing it rather than a closer one
        refs = [t for t in tree.find_all(exp.Table) if t.name.lower() == old.lower() and not t.db and _bound_cte(t) is cte]
        for t in refs:
            if not t.alias:
                t.set("alias", exp.TableAlias(this=exp.to_identifier(old, quoted=t.this.quoted)))
            t.set("this", exp.to_identifier(new))
        cte.args["alias"].set("this", exp.to_identifier(new))


def _bound_cte(table):
    """The CTE a table reference reads, or None when it reads a real table (same scoping as _visible_ctes)."""
    from sqlglot import exp
    name = table.name.lower()
    above = list(_ancestors(table))
    node, child = table.parent, table
    while node is not None:
        w = node.args.get("with_") or node.args.get("with")
        if isinstance(w, exp.With):
            ctes = list(w.expressions)
            inside = next((i for i, c in enumerate(ctes) if c is child or any(a is c for a in above)), None)
            for c in reversed(ctes if inside is None else ctes[:inside]):
                if c.alias_or_name.lower() == name:
                    return c
        child, node = node, node.parent
    return None


def _one_statement(sql: str, dialect: str) -> str:
    """The statement as written, without a closing semicolon. More than one statement is refused."""
    import sqlglot
    tokens = sqlglot.Dialect.get_or_raise(dialect).tokenize(sql)
    semis = [t for t in tokens if t.token_type.name == "SEMICOLON"]
    if not semis:
        return sql.strip()
    if any(t.token_type.name != "SEMICOLON" and t.start > semis[0].start for t in tokens):
        raise ValueError("the file holds more than one statement")
    return sql[:semis[0].start].strip()


def _combine(name: str, texts: dict[str, str], dialect: str) -> tuple[str, set[str]]:
    """(the model as one statement, the base tables it reads). Nothing is rewritten: the models it reads are put in
    front of it as CTEs, each exactly as written, so the engine and the dialect gate see the real text."""
    import sqlglot
    from sqlglot import exp
    order: list[str] = []
    base: set[str] = set()

    def visit(n: str, seen: tuple) -> None:
        if len(seen) > MAX_DEPTH:
            raise ValueError("models nested deeper than %d (cycle?)" % MAX_DEPTH)
        tree = sqlglot.parse_one(_one_statement(texts[n], dialect), read=dialect)
        for t in tree.find_all(exp.Table):
            r = t.name.lower()
            if not r or r in _visible_ctes(t) and not t.args.get("db"):
                continue
            if r not in texts:
                base.add(r)
                continue
            if t.args.get("db") or t.this.args.get("quoted") and t.name != r:
                raise ValueError(f"{t.sql(dialect=dialect)} may or may not be the project model {r}")
            if r in seen:
                raise ValueError(f"models read each other in a cycle at {r}")
            if checkedit._JINJA.search(texts[r]):
                raise ValueError(f"the model {r} contains Jinja")
            visit(r, seen + (r,))
            if r not in order:
                order.append(r)

    visit(name, (name,))
    body = _one_statement(texts[name], dialect)
    if not order:
        return body, base
    if any(not re.fullmatch(r"[a-z_][a-z0-9_]*", m) for m in order):
        raise ValueError("a model it reads has a name that is not a plain SQL name")
    ctes = ",\n".join(f"{m} AS (\n{_one_statement(texts[m], dialect)}\n)" for m in order)
    return f"WITH {ctes}\nSELECT * FROM (\n{body}\n) AS fw_model", base


def _compare(old_sql: str, new_sql: str, need: set[str], schemas: dict, schema_text: str | None, dialect: str | None,
             ordered: bool, max_cases: int, seed: int) -> dict:
    missing = sorted(t for t in need if t not in {x.lower() for x in schemas})
    if missing:
        return {"status": "UNVERIFIED", "reason": "no schema for base table(s) " + ", ".join(missing),
                "fix": "add CREATE TABLE statements for them to a schema.sql in the project (or next to the model)"}
    res, record = checkedit.compare_sql(old_sql, new_sql, schema_text, dialect, ordered, max_cases, seed)
    if record is not None:
        res["record"] = record
    return res


def _collect_schemas(root: Path, files: list[Path], dialect: str | None) -> tuple[dict, str | None, list[str]]:
    """(tables by name, the schema files as one schema text, notes). No schema file at all: ({}, None, [])."""
    from fixwitness import sqlequiv
    schemas: dict = {}
    texts: list[str] = []
    notes: list[str] = []
    seen: set[Path] = set()
    for f in files:
        sp = checkedit.find_schema_file(f)
        if not sp or sp in seen:
            continue
        seen.add(sp)
        try:
            text = sp.read_text(encoding="utf-8")
            found = sqlequiv.parse_schema(text, dialect)
        except Exception as exc:
            notes.append(f"could not read schema {sp}: {exc}")
            continue
        clash = sorted(t for t in found if t in schemas and schemas[t] != found[t])
        if clash:
            notes.append(f"schema files disagree on {', '.join(clash)}; {sp} was not used")
            continue
        schemas.update(found)
        texts.append(text)
    if not texts:
        return schemas, None, notes
    if len(texts) == 1:
        return schemas, texts[0], notes
    if all(t.lstrip().startswith("{") for t in texts):
        merged: dict = {}
        for t in texts:
            merged.update(json.loads(t))
        return schemas, json.dumps(merged), notes
    if not any(t.lstrip().startswith("{") for t in texts):
        return schemas, "\n;\n".join(t.strip().rstrip(";") for t in texts) + ";", notes
    notes.append("schema files mix JSON and SQL, which are not merged; only the first was used")
    first = sqlequiv.parse_schema(texts[0], dialect)
    return first, texts[0], notes


def check_edits(paths: list[str] | None = None, root: str = ".", base: str = "HEAD", dialect: str | None = None,
                ordered: bool = False, max_cases: int = 200, seed: int = 1337, out_dir: str | None = ".fixwitness") -> dict:
    """Check every changed SQL/Python file and everything downstream of the changed SQL models. Never raises."""
    given = checkedit.normal_dialect(dialect)   # None stays None for the comparison: `verify`'s gates depend on it
    dialect = given or "duckdb"                 # to read which model reads which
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
    sql_changed: dict[str, tuple[str, str]] = {}
    for p, s in sorted(changed.items()):
        if not p.endswith(".sql") or _is_schema_file(Path(p)):
            continue
        k = Path(p).stem.lower()
        if k not in dups and k not in sql_changed:
            sql_changed[k] = (p, s)
            continue
        # two files with one name cannot be told apart by the models that read them: never drop a changed one
        results.append({"model": k, "path": p, "role": "deleted" if s == "D" else "edited", "status": "UNVERIFIED",
                        "reason": "another .sql file has the same name, so this change was not checked",
                        "fix": "run check_edit on this file itself"})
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
            # never SAME: the project no longer builds this table or view, and tools outside the repository may read it
            results.append({"model": k, "path": p, "role": "deleted", "status": "DIFFERS",
                            "reason": ("model deleted but still read by " + ", ".join(still)) if still
                            else "model deleted: its table or view is no longer built (no model in the project reads it)"})

    schema_files = [models[k] for k in targets if k in models] + [models[k] for k in new_text if k in models and k in seen]
    schemas, schema_text, schema_notes = _collect_schemas(rootp, schema_files, given)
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
        sql_dialect, dialect_note = checkedit.resolve_dialect(given, [old_text[k], new_text[k]], p)
        try:
            o, need_old = _combine(k, old_text, sql_dialect or "duckdb")
            n, need_new = _combine(k, new_text, sql_dialect or "duckdb")
        except Exception as exc:
            row.update(status="UNVERIFIED", reason=f"could not combine the models: {exc}", fix="simplify the SQL or pass the compiled files")
            results.append(row)
            continue
        if o == n:
            row.update(status="SAME", reason="identical after combining the models", proved=True, inputs=0, evidence="identical statement")
            results.append(row)
            continue
        res = _compare(o, n, need_old | need_new, schemas, schema_text, sql_dialect, ordered, max_cases, seed)
        if dialect_note:
            res["dialect_note"] = dialect_note
        rec = res.pop("record", None)
        row.update(res)
        if rec is not None and res["status"] == "DIFFERS" and out_dir:
            d = Path(out_dir)
            d.mkdir(parents=True, exist_ok=True)
            rp = d / f"check-edits-{k}.json"
            from fixwitness.proofenvelope import add
            rp.write_text(json.dumps(add(rec, proof_path=rp), indent=2, default=repr), encoding="utf-8")
            row["record_path"] = str(rp)
            row["replay"] = f"fixwitness sql-equiv --replay {rp}"
        results.append(row)

    for p, st in sorted(changed.items()):
        if p.endswith(".py"):
            if st == "D":
                continue
            r = checkedit.check_edit(str(rootp / p), base, None, None, given, ordered, max_cases, seed, out_dir)
            results.append({"model": Path(p).stem, "path": p, "role": "edited", **{k: v for k, v in r.items() if k not in ("path", "base")}})
    not_checked.append("dbt tests, docs, grants, hooks and anything outside the .sql/.py files")
    not_checked.append("readers outside this repository (dashboards, other projects)")
    if not results:
        return {"status": "SAME", "base": base, "models": [], "not_checked": not_checked,
                "reason": "no edited model has an old version to compare and no existing model is downstream of an edit (new files only)"}
    order = {"DIFFERS": 0, "UNVERIFIED": 1, "SAME": 2}
    results.sort(key=lambda r: (order.get(r["status"], 3), r["role"] != "edited", r["model"]))
    statuses = {r["status"] for r in results}
    status = "DIFFERS" if "DIFFERS" in statuses else "UNVERIFIED" if "UNVERIFIED" in statuses or not results else "SAME"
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
    else:
        lines.append("SAME is evidence on generated inputs, not a formal proof.")
    if res.get("not_checked"):
        lines.append("Not checked: " + "; ".join(res["not_checked"]) + ".")
    return "\n".join(lines)
