"""Is a counterexample legal under the project's own dbt tests? Check it, repair it if it is not, and say what was done.

Why: a counterexample that breaks a test the project itself declares (a NULL in a not_null column, two rows with one unique
key, a value outside accepted_values, a child row without a parent) shows a difference on data the project would reject. It is
not wrong, but a reader should not be handed it as if it were real data. After a FAIL_DIVERGENCE with a project given, the
counterexample's tables are checked against every test on those tables and on the model's own OLD output. Illegal -> a small,
bounded repair (fill NULLs, drop duplicates, pick an accepted value, drop orphan children), then the old/new diff is run
again. The result is only ever additive: `rec["witness_legality"]`, and `repro_sql` is replaced only by a repaired script
that still shows a difference and passes every checked test. The verdict is never changed here.

Status values: "passes_tests" (checked, nothing violated; column types are checked only when a catalog or built DuckDB is found, and tests on tables the witness does not contain are NOT checked), "repaired" (violated, repaired, still different), "violates" (violated;
the repair removed the difference or could not be completed: no legal witness found), "unchecked" (no tests apply, or the
check could not run). Tests with a `where` filter, severity warn and tests this module does not know are skipped and listed.
"""
from __future__ import annotations

import re
from typing import Any

KNOWN = ("not_null", "unique", "accepted_values", "relationships", "unique_combination_of_columns")
_MAX_ROUNDS = 6
_ident = re.compile(r"[A-Za-z_]\w*")


def project_rules(graph: dict | None) -> tuple[list[dict], list[str]]:
    """[{"kind", "table", "cols", "values", "parent", "pcol"}] from the manifest tests, and the tests skipped (with why)."""
    rules: list[dict] = []
    skipped: list[str] = []
    if not isinstance(graph, dict):
        return rules, skipped
    nodes = graph.get("nodes") or {}
    sources = graph.get("sources") or {}

    def rel_name(node_id: str) -> str | None:
        node = nodes.get(node_id) if isinstance(nodes, dict) else None
        if isinstance(node, dict) and node.get("resource_type") in ("model", "seed", "snapshot"):
            return node.get("alias") or node.get("name")
        snode = sources.get(node_id) if isinstance(sources, dict) else None
        if isinstance(snode, dict):
            return snode.get("identifier") or snode.get("name")
        return None

    for node in (nodes.values() if isinstance(nodes, dict) else []):
        if not isinstance(node, dict) or node.get("resource_type") != "test":
            continue
        meta = node.get("test_metadata")
        label = node.get("name") or "test"
        if not isinstance(meta, dict):
            skipped.append(f"{label}: singular test")
            continue
        kind = meta.get("name")
        cfg = node.get("config") or {}
        if kind not in KNOWN:
            skipped.append(f"{label}: unknown kind {kind}")
            continue
        if isinstance(cfg, dict) and (cfg.get("where") or cfg.get("enabled") is False or cfg.get("severity") == "warn"):
            skipped.append(f"{label}: where/disabled/warn")
            continue
        kw = meta.get("kwargs") or {}
        target = node.get("attached_node")
        if not target:
            dep = (node.get("depends_on") or {}).get("nodes") or []
            target = dep[0] if dep else None
        table = rel_name(target) if isinstance(target, str) else None
        if not table:
            skipped.append(f"{label}: no table")
            continue
        if kind == "unique_combination_of_columns":
            cols = list(kw.get("combination_of_columns") or [])
        else:
            col = kw.get("column_name") or node.get("column_name")
            cols = [col] if col else []
        if not cols or not all(isinstance(c, str) and _ident.fullmatch(c) for c in cols):
            skipped.append(f"{label}: column not a plain identifier")
            continue
        rule: dict[str, Any] = {"kind": "unique" if kind == "unique_combination_of_columns" else kind,
                                "table": table, "cols": cols, "label": label}
        if kind == "accepted_values":
            vals = kw.get("values")
            if not isinstance(vals, list) or not vals or kw.get("quote") is False:
                skipped.append(f"{label}: values not a plain list")
                continue
            rule["values"] = [str(v) for v in vals]
        if kind == "relationships":
            m = re.search(r"ref\(\s*['\"](\w+)['\"]\s*\)|source\(\s*['\"]\w+['\"]\s*,\s*['\"](\w+)['\"]\s*\)", str(kw.get("to")))
            fld = kw.get("field")
            if not m or not isinstance(fld, str) or not _ident.fullmatch(fld):
                skipped.append(f"{label}: parent not resolvable")
                continue
            rule["parent"] = (m.group(1) or m.group(2))
            rule["pcol"] = fld
        rules.append(rule)
    return rules, skipped


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _violations(con, rules: list[dict], tables: set[str], alias: dict[str, str]) -> list[tuple[dict, str]]:
    """Rules that fail now. `alias` maps a rule's table name to the table in `con` (the model's old output uses it)."""
    out: list[tuple[dict, str]] = []
    present = {t.lower(): t for t in tables}
    for r in rules:
        t = present.get(alias.get(r["table"].lower(), r["table"]).lower())
        if t is None:
            continue
        have = {c[0].lower(): c[0] for c in con.execute(f"describe {_q(t)}").fetchall()}
        if not all(c.lower() in have for c in r["cols"]):
            continue
        cols = [have[c.lower()] for c in r["cols"]]
        if r["kind"] == "not_null":
            bad = con.execute(f"select count(*) from {_q(t)} where {_q(cols[0])} is null").fetchone()[0]
        elif r["kind"] == "unique":
            nn = " and ".join(f"{_q(c)} is not null" for c in cols)
            grp = ", ".join(_q(c) for c in cols)
            bad = con.execute(f"select count(*) from (select 1 from {_q(t)} where {nn} group by {grp} having count(*) > 1)").fetchone()[0]
        elif r["kind"] == "accepted_values":
            vals = ", ".join("'" + v.replace("'", "''") + "'" for v in r["values"])
            bad = con.execute(f"select count(*) from {_q(t)} where {_q(cols[0])} is not null and cast({_q(cols[0])} as varchar) not in ({vals})").fetchone()[0]
        elif r["kind"] == "relationships":
            p = present.get(alias.get(r["parent"].lower(), r["parent"]).lower())
            if p is None:
                continue          # the parent is not part of the witness: rows may exist there
            ph = {c[0].lower(): c[0] for c in con.execute(f"describe {_q(p)}").fetchall()}
            if r["pcol"].lower() not in ph:
                continue
            pc = ph[r["pcol"].lower()]
            bad = con.execute(f"select count(*) from {_q(t)} where {_q(cols[0])} is not null and {_q(cols[0])} not in "
                              f"(select {_q(pc)} from {_q(p)} where {_q(pc)} is not null)").fetchone()[0]
        else:
            continue
        if bad:
            out.append((r, f"{r['kind']}:{r['table']}.{','.join(r['cols'])}"))
    return out


def _type_violations(con, tables: set[str], types: dict[str, dict[str, str]]) -> list[str]:
    """Columns whose witness values cannot live in the type the project built (a text 'abc' in a BOOLEAN column)."""
    out: list[str] = []
    for t in sorted(tables):
        bt = types.get(t.lower())
        if not bt:
            continue
        for col, wty in con.execute(f"select column_name, data_type from information_schema.columns where table_name = ?", [t]).fetchall():
            built = bt.get(col.lower())
            if not built or built.upper() == str(wty).upper():
                continue
            try:
                bad = con.execute(
                    f"select count(*) from {_q(t)} where {_q(col)} is not null and (try_cast({_q(col)} as {built}) is null "
                    f"or try_cast(try_cast({_q(col)} as {built}) as {wty}) is distinct from {_q(col)})").fetchone()[0]
            except Exception:
                bad = 0
            if bad:
                out.append(f"type:{t}.{col} {wty}->{built}")
    return out


def catalog_types(project: str | None, catalog: str | None = None) -> dict[str, dict[str, str]]:
    """{table (lower): {column (lower): type}} from a catalog.json, else from the DuckDB file the profile points to."""
    import json
    import os
    from pathlib import Path
    try:
        paths = [Path(catalog)] if catalog else ([Path(project) / "target" / "catalog.json"] if project else [])
        for cp in paths:
            if cp.is_file():
                cat = json.loads(cp.read_text(encoding="utf-8"))
                out: dict[str, dict[str, str]] = {}
                for sec in ("nodes", "sources"):
                    for node in (cat.get(sec) or {}).values():
                        name = (node.get("metadata") or {}).get("name")
                        cols = node.get("columns") or {}
                        if name and cols:
                            out[name.lower()] = {c.lower(): str(v.get("type")) for c, v in cols.items() if v.get("type")}
                if out:
                    return out
        if not project:
            return {}
        import duckdb
        import yaml
        proj = Path(project)
        pdir = Path(os.environ.get("DBT_PROFILES_DIR", "")) if os.environ.get("DBT_PROFILES_DIR") else proj
        pf = pdir / "profiles.yml"
        if not pf.is_file():
            pf = proj / "profiles.yml"
        if not pf.is_file():
            return {}
        prof = yaml.safe_load(pf.read_text(encoding="utf-8")) or {}
        name = None
        pyml = proj / "dbt_project.yml"
        if pyml.is_file():
            name = (yaml.safe_load(pyml.read_text(encoding="utf-8")) or {}).get("profile")
        entry = prof.get(name) or (next(iter(prof.values())) if prof else {})
        outputs = (entry or {}).get("outputs") or {}
        target = outputs.get((entry or {}).get("target")) or (next(iter(outputs.values())) if outputs else {})
        if (target or {}).get("type") != "duckdb" or not target.get("path"):
            return {}
        dbp = Path(str(target["path"]))
        if not dbp.is_absolute():
            dbp = proj / dbp
        if not dbp.is_file():
            return {}
        con = duckdb.connect(str(dbp), read_only=True)
        out = {}
        for tbl, col, ty in con.execute("select table_name, column_name, data_type from information_schema.columns "
                                        "where table_schema not in ('information_schema','pg_catalog')").fetchall():
            out.setdefault(tbl.lower(), {}).setdefault(col.lower(), str(ty))
        con.close()
        return out
    except Exception:
        return {}


def _diff(con) -> int:
    if len(con.execute("describe old_query").fetchall()) != len(con.execute("describe new_query").fetchall()):
        return 1                    # the output columns themselves differ
    a = con.execute("select count(*) from (select * from old_query except all select * from new_query)").fetchone()[0]
    b = con.execute("select count(*) from (select * from new_query except all select * from old_query)").fetchone()[0]
    return a + b


def _repair(con, rule: dict, tables: dict[str, str], alias: dict[str, str]) -> str | None:
    t = tables.get(alias.get(rule["table"].lower(), rule["table"]).lower())
    if t is None:
        return None
    have = {c[0].lower(): c[0] for c in con.execute(f"describe {_q(t)}").fetchall()}
    cols = [have[c.lower()] for c in rule["cols"]]
    c0 = cols[0]
    if rule["kind"] == "not_null":
        ty = str(con.execute(f"select typeof({_q(c0)}) from {_q(t)} limit 1").fetchone()[0]).upper()
        if any(k in ty for k in ("INT", "DOUBLE", "DECIMAL", "FLOAT", "REAL")):
            # a distinct value per row keeps a unique column unique
            con.execute(f"update {_q(t)} set {_q(c0)} = (select coalesce(max({_q(c0)}), 0) from {_q(t)}) + rowid + 1 where {_q(c0)} is null")
        else:
            fill = ("FALSE" if "BOOL" in ty else "DATE '2024-01-01'" if ty == "DATE"
                    else "TIMESTAMP '2024-01-01 00:00:00'" if "TIMESTAMP" in ty else "'x' || cast(rowid as varchar)")
            con.execute(f"update {_q(t)} set {_q(c0)} = {fill} where {_q(c0)} is null")
        return f"filled NULLs in {t}.{c0}"
    if rule["kind"] == "unique":
        grp = ", ".join(_q(c) for c in cols)
        con.execute(f"delete from {_q(t)} where rowid not in (select min(rowid) from {_q(t)} group by {grp}) "
                    f"and ({' and '.join(_q(c) + ' is not null' for c in cols)})")
        return f"dropped duplicate rows of {t}({','.join(cols)})"
    if rule["kind"] == "accepted_values":
        v = rule["values"][0].replace("'", "''")
        vals = ", ".join("'" + x.replace("'", "''") + "'" for x in rule["values"])
        con.execute(f"update {_q(t)} set {_q(c0)} = '{v}' where {_q(c0)} is not null and cast({_q(c0)} as varchar) not in ({vals})")
        return f"set {t}.{c0} to an accepted value"
    if rule["kind"] == "relationships":
        p = tables.get(alias.get(rule["parent"].lower(), rule["parent"]).lower())
        if p is None:
            return None
        ph = {c[0].lower(): c[0] for c in con.execute(f"describe {_q(p)}").fetchall()}
        pc = ph[rule["pcol"].lower()]
        con.execute(f"delete from {_q(t)} where {_q(c0)} is not null and {_q(c0)} not in (select {_q(pc)} from {_q(p)} where {_q(pc)} is not null)")
        return f"dropped {t} rows without a parent in {p}"
    return None


def _lit(v) -> str:
    import datetime as dt
    import decimal
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, (int, decimal.Decimal)):
        return str(v)
    if isinstance(v, float):
        return repr(v) if v == v and v not in (float("inf"), float("-inf")) else "'NaN'::DOUBLE"
    if isinstance(v, dt.datetime):
        return f"TIMESTAMP '{v.isoformat(sep=' ')}'"
    if isinstance(v, dt.date):
        return f"DATE '{v.isoformat()}'"
    return "'" + str(v).replace("'", "''") + "'"


def _rebuild_script(con, base_script: str, tables: list[str]) -> str:
    """The original script with its INSERT statements replaced by the repaired rows (DDL and views unchanged)."""
    keep = [ln for ln in base_script.splitlines() if not ln.lstrip().upper().startswith("INSERT INTO")]
    ins = []
    for t in tables:
        for row in con.execute(f"select * from {_q(t)}").fetchall():
            ins.append(f"INSERT INTO {_q(t)} VALUES ({', '.join(_lit(v) for v in row)});")
    idx = next((i for i, ln in enumerate(keep) if ln.lstrip().upper().startswith("CREATE VIEW")), len(keep))
    return "\n".join(keep[:idx] + ins + keep[idx:]) + "\n"


def annotate(rec: dict, graph: dict | None, model_name: str | None = None, repair: bool = True,
             types: dict[str, dict[str, str]] | None = None) -> dict:
    """Add rec["witness_legality"] for a FAIL_DIVERGENCE with a reproducer script; never changes the verdict."""
    try:
        if rec.get("status") != "FAIL_DIVERGENCE" or not rec.get("repro_sql"):
            return rec
        rules, skipped = project_rules(graph)
        if not rules:
            rec["witness_legality"] = {"status": "unchecked", "reason": "no project tests apply" if graph else "no project given",
                                       "violations": [], "repairs": [], "skipped_tests": skipped[:20]}
            return rec
        import duckdb
        script = rec["repro_sql"]
        con = duckdb.connect(":memory:")
        con.execute(script)
        tables = {r[0].lower(): r[0] for r in con.execute(
            "select table_name from information_schema.tables where table_type='BASE TABLE'").fetchall()}
        alias: dict[str, str] = {}
        out_tbl = None
        if model_name:
            try:
                out_tbl = "__old_output"
                con.execute(f"create table {_q(out_tbl)} as select * from old_query")
                alias[model_name.lower()] = out_tbl
                tables[out_tbl.lower()] = out_tbl
            except Exception:
                out_tbl = None
        def input_tables() -> list[str]:
            return [t for k, t in tables.items() if t != out_tbl]
        viol = _violations(con, rules, set(tables.values()), alias)
        type_viol = _type_violations(con, set(input_tables()), types or {}) if types else []
        before = [v for _, v in viol] + type_viol
        if not viol and not type_viol:
            rec["witness_legality"] = {"status": "passes_tests", "violations": [], "repairs": [], "skipped_tests": skipped[:20],
                                       "checked_rules": len(rules), "types_checked": bool(types)}
            return rec
        repairs: list[str] = []
        if repair:
            for _ in range(_MAX_ROUNDS):
                if not viol:
                    break
                for r, _name in viol:
                    if out_tbl and alias.get(r["table"].lower()) == out_tbl:
                        continue      # a test on the model's own output is reported, not repaired
                    note = _repair(con, r, tables, alias)
                    if note and note not in repairs:
                        repairs.append(note)
                if out_tbl:
                    con.execute(f"drop table if exists {_q(out_tbl)}")
                    con.execute(f"create table {_q(out_tbl)} as select * from old_query")
                viol = _violations(con, rules, set(tables.values()), alias)
        still_bad = [v for _, v in viol] + type_viol      # types are reported, not repaired
        differs = _diff(con) > 0
        if not still_bad and differs:
            rec["witness_legality_original_repro_sql"] = rec["repro_sql"]
            rec["repro_sql"] = _rebuild_script(con, script, input_tables())
            rec["witness_legality"] = {"status": "repaired", "violations": before, "repairs": repairs,
                                       "skipped_tests": skipped[:20], "checked_rules": len(rules)}
        else:
            why = ("the repair removed the difference: no legal witness found" if not still_bad and not differs
                   else "could not repair: " + ", ".join(still_bad[:5]))
            rec["witness_legality"] = {"status": "violates", "violations": before, "repairs": repairs, "reason": why,
                                       "skipped_tests": skipped[:20], "checked_rules": len(rules)}
        return rec
    except Exception as exc:       # the check must never break a verdict
        rec["witness_legality"] = {"status": "unchecked", "reason": f"legality check failed: {type(exc).__name__}: {str(exc)[:80]}",
                                   "violations": [], "repairs": []}
        return rec


def summary_line(rec: dict) -> str | None:
    w = rec.get("witness_legality")
    if not isinstance(w, dict):
        return None
    st = w.get("status")
    if st == "passes_tests":
        extra = f"; {len(w['skipped_tests'])} other tests not checked" if w.get("skipped_tests") else ""
        return f"witness passes {w.get('checked_rules', 0)} project tests ({'column types checked' if w.get('types_checked') else 'column types not checked'}; upstream raw tests not checked){extra}"
    if st == "repaired":
        return f"witness repaired to satisfy project tests ({'; '.join(w.get('repairs', []))}); the difference remains"
    if st == "violates":
        return f"witness breaks project tests ({', '.join(w.get('violations', [])[:4])}); {w.get('reason', '')}"
    return f"witness legality unchecked: {w.get('reason', '')}"


def graph_for(project: str | None, manifest: str | None, dbt_parse: bool) -> dict | None:
    """The dbt graph of the OLD project: a given manifest, or `dbt parse` when --dbt-parse is set; otherwise None."""
    try:
        from fixwitness import dbtrender
        if manifest:
            return dbtrender.load_graph(manifest)
        if project and dbt_parse:
            return dbtrender.run_dbt_parse(project)
    except Exception:
        return None
    return None
