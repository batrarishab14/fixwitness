"""dbt_impact: downstream dbt impact from compiled manifests with generated source inputs.

Reads old and new compiled dbt manifests (`dbt compile`), finds every changed model and every model
downstream of a change, inlines project models down to base tables (sources/seeds), builds a combined
input schema (user --schema > manifest declared columns > SQL-inferred schema), and checks each model with
`sqlequiv.check_equivalence`. Never runs `dbt`, never needs warehouse data.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import sys
import time
import tempfile
from pathlib import Path

from fixwitness import casttypes, checkedits, dbtmode, sqlequiv, standalone
from fixwitness.notcompiled import flag_uncompiled_changes

_INFERRED = " [schema INFERRED from the SQL, not from your real tables; real column types might differ]"


def _load_graph(manifest: str | Path | dict, project: str | Path | None) -> tuple[dbtmode.Graph, dict]:
    proj = Path(project) if project is not None else None
    if isinstance(manifest, dict):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td) / "manifest.json"
            tmp.write_text(json.dumps(manifest), encoding="utf-8")
            return dbtmode.read_manifest(tmp, proj), manifest
    p = Path(manifest)
    return dbtmode.read_manifest(p, proj), json.loads(p.read_text(encoding="utf-8"))


def merge_catalog(raw: dict, catalog: dict | str | Path | None) -> dict:
    """Fill the empty `columns` of manifest seeds, sources and models with the types of a dbt catalog.json
    (`dbt docs generate`: the warehouse's own column list, e.g. the seeded tables). Declared columns in the manifest win.
    Returns raw (changed in place)."""
    if catalog is None:
        return raw
    if not isinstance(catalog, dict):
        catalog = json.loads(Path(catalog).read_text(encoding="utf-8"))
    for section, cat_section in (("nodes", "nodes"), ("sources", "sources")):
        cat = catalog.get(cat_section) or {}
        for uid, node in (raw.get(section) or {}).items():
            have = node.get("columns") or {}
            got = (cat.get(uid) or {}).get("columns") or {}
            if not got:
                continue
            merged = dict(have)
            for cname, meta in got.items():
                key = next((k for k in merged if k.lower() == cname.lower()), None)
                if key is None:
                    merged[cname] = {"name": meta.get("name", cname), "data_type": meta.get("type")}
                elif not (merged[key] or {}).get("data_type") and meta.get("type"):
                    merged[key] = dict(merged[key] or {}, data_type=meta["type"])
            node["columns"] = merged
    return raw


def _declared_columns(raw_old: dict, raw_new: dict, g0: dbtmode.Graph, g1: dbtmode.Graph,
                      dialect: str | None, include_models: bool = False) -> dict[str, dict[str, str]]:
    """Declared column kinds of seeds and sources in both manifests ({lower table: {lower column: kind}})."""
    out: dict[str, dict[str, str]] = {}
    rel_to_name = {**g0.relations, **g1.relations}

    def take(tname: str, cols, untyped: str | None = "text") -> None:
        if not tname or not isinstance(cols, dict) or not cols:
            return
        tbl = out.setdefault(tname.lower(), {})
        for cname, meta in cols.items():
            if not isinstance(meta, dict):
                continue
            key = (meta.get("name") or cname).lower()
            dtype = meta.get("data_type")
            if dtype:
                tbl[key] = sqlequiv._nested_kind(str(dtype), dialect)
            else:
                tbl.setdefault(key, untyped)

    for raw in (raw_old, raw_new):
        for node in (raw.get("nodes") or {}).values():
            rtype = node.get("resource_type")
            if rtype == "seed" or (
                include_models
                and rtype == "model"
                and (node.get("config") or {}).get("materialized") != "ephemeral"
            ):
                # a model's documented column with no data_type is only a name: its kind is left to inference
                take(rel_to_name.get(node.get("relation_name") or "") or node.get("name") or "", node.get("columns"),
                     None if rtype == "model" else "text")
        for src in (raw.get("sources") or {}).values():
            take(rel_to_name.get(src.get("relation_name") or "") or src.get("identifier") or src.get("name") or "",
                 src.get("columns"))
    return out


def _seed_columns(g0: dbtmode.Graph, g1: dbtmode.Graph, dialect: str | None) -> dict[str, dict[str, str]]:
    """Column kinds read from the seed files themselves ({lower table: {lower column: kind}}). Used only for a model
    that gets no schema without them: dbt lists no columns for a seed that its yml does not document."""
    out: dict[str, dict[str, str]] = {}
    for g in (g0, g1):
        for name, path in g.seeds.items():
            for column, kind in dbtmode.seed_column_types(path).items():
                out.setdefault(name.lower(), {})[column.lower()] = sqlequiv._nested_kind(kind, dialect)
    return out


def _with_seed_columns(manifest_schema: dict, seeds: dict, stated: set, reads: set[str]) -> dict:
    """manifest_schema plus the columns of the seeds read; a type that someone wrote down stays."""
    out = {t: {c.lower(): k for c, k in cols.items()} for t, cols in manifest_schema.items() if t.lower() not in seeds}
    for table in seeds.keys() & reads:
        cols = {c.lower(): k for t, listed in manifest_schema.items() if t.lower() == table for c, k in listed.items()}
        cols.update({c: k for c, k in seeds[table].items() if (table, c) not in stated or c not in cols})
        out[table] = cols
    return out


def _declared_types(raw_old: dict, raw_new: dict, g0: dbtmode.Graph, g1: dbtmode.Graph,
                    include_models: bool = False) -> dict[str, dict[str, str]]:
    """Declared SQL types of seed and source columns as written ({lower table: {lower column: data_type}})."""
    out: dict[str, dict[str, str]] = {}
    rel_to_name = {**g0.relations, **g1.relations}

    def take(tname: str, cols) -> None:
        if not tname or not isinstance(cols, dict):
            return
        for cname, meta in cols.items():
            if isinstance(meta, dict) and meta.get("data_type"):
                out.setdefault(tname.lower(), {})[(meta.get("name") or cname).lower()] = str(meta["data_type"])

    for raw in (raw_old, raw_new):
        for node in (raw.get("nodes") or {}).values():
            rtype = node.get("resource_type")
            if rtype == "seed" or (
                include_models
                and rtype == "model"
                and (node.get("config") or {}).get("materialized") != "ephemeral"
            ):
                take(rel_to_name.get(node.get("relation_name") or "") or node.get("name") or "", node.get("columns"))
        for src in (raw.get("sources") or {}).values():
            take(rel_to_name.get(src.get("relation_name") or "") or src.get("identifier") or src.get("name") or "",
                 src.get("columns"))
    return out


_PRUNE_THRESHOLD = 40


def _model_source_sig(raw: dict) -> dict[str, tuple[str, str]]:
    """Map non-ephemeral model name -> source file signature (raw_code/raw_sql or checksum)."""
    out: dict[str, tuple[str, str]] = {}
    for node in (raw.get("nodes") or {}).values():
        if node.get("resource_type") != "model":
            continue
        if (node.get("config") or {}).get("materialized") == "ephemeral":
            continue
        name = node.get("name")
        if not name:
            continue
        raw_code = node.get("raw_code")
        if raw_code is None:
            raw_code = node.get("raw_sql")
        ck = node.get("checksum")
        ck_val = ck.get("checksum") if isinstance(ck, dict) else None
        if raw_code is not None:
            out[name] = ("raw", str(raw_code))
        elif ck_val is not None:
            out[name] = ("ck", str(ck_val))
    return out


def _collect_refs_and_stars(queries: list[str], read_tables: set[str], dialect: str | None
                            ) -> tuple[set[str], set[str]]:
    """Return (referenced_column_names_lower, starred_table_names_lower) for pruning wide tables.
    If any query fails to parse, all read_tables are marked starred so nothing is pruned."""
    import sqlglot
    from sqlglot import exp

    refs: set[str] = set()
    starred: set[str] = set()
    low_reads = {t.lower() for t in read_tables}

    def _is_count_star(star: exp.Star) -> bool:
        p = star.parent
        if isinstance(p, exp.Count):
            return True
        if isinstance(p, exp.Distinct) and isinstance(p.parent, exp.Count):
            return True
        return False

    for sql in queries:
        try:
            tree = sqlglot.parse_one(sql, read=dialect)
        except Exception:
            return refs, set(low_reads)

        ctes = list(tree.find_all(exp.CTE))
        cte_base: dict[str, set[str]] = {c.alias_or_name.lower(): set() for c in ctes if c.alias_or_name}
        for _ in range(len(ctes) + 1):
            updated = False
            for cte in ctes:
                cname = cte.alias_or_name.lower()
                if not cname:
                    continue
                deps = set(cte_base.get(cname, set()))
                for tbl in cte.find_all(exp.Table):
                    tname = tbl.name.lower()
                    if not tname:
                        continue
                    if tname in cte_base and tname != cname:
                        deps |= cte_base[tname]
                    elif tname in low_reads:
                        deps.add(tname)
                if deps != cte_base.get(cname, set()):
                    cte_base[cname] = deps
                    updated = True
            if not updated:
                break

        def _resolve_tables(sel: exp.Select) -> tuple[set[str], dict[str, set[str]], bool, bool]:
            all_t: set[str] = set()
            by_alias: dict[str, set[str]] = {}
            saw_unknown = False
            sources: list = []
            frm = sel.args.get("from_") or sel.args.get("from")
            if frm is not None and getattr(frm, "this", None) is not None:
                sources.append(frm.this)
            for j in sel.args.get("joins") or []:
                if getattr(j, "this", None) is not None:
                    sources.append(j.this)
            for src in sources:
                if isinstance(src, exp.Table):
                    tname = src.name.lower()
                    alias = (src.alias_or_name or tname).lower()
                    if tname in cte_base:
                        targets = set(cte_base[tname])
                    elif tname in low_reads:
                        targets = {tname}
                    else:
                        targets = set()
                elif isinstance(src, exp.Subquery):
                    alias = (src.alias_or_name or "").lower()
                    targets = set()
                    for tbl in src.find_all(exp.Table):
                        tn = tbl.name.lower()
                        if tn in cte_base:
                            targets |= cte_base[tn]
                        elif tn in low_reads:
                            targets.add(tn)
                else:
                    saw_unknown = True
                    continue
                all_t |= targets
                if alias:
                    by_alias.setdefault(alias, set()).update(targets)
                if isinstance(src, exp.Table) and src.name:
                    by_alias.setdefault(src.name.lower(), set()).update(targets)
            return all_t, by_alias, bool(sources), saw_unknown

        for col in tree.find_all(exp.Column):
            if isinstance(col.this, exp.Star):
                continue
            if col.name:
                refs.add(col.name.lower())

        for j in tree.find_all(exp.Join):
            for u in j.args.get("using") or []:
                uname = getattr(u, "name", None)
                if uname:
                    refs.add(uname.lower())
            kind = str(j.args.get("kind") or "").upper()
            method = str(j.args.get("method") or "").upper()
            if "NATURAL" in kind or "NATURAL" in method:
                sel = j.find_ancestor(exp.Select)
                if sel is not None:
                    all_t, _, has_src, saw_unk = _resolve_tables(sel)
                    starred |= all_t
                    if not has_src or saw_unk:
                        starred |= low_reads
                else:
                    starred |= low_reads

        for star in tree.find_all(exp.Star):
            if _is_count_star(star):
                continue
            sel = star.find_ancestor(exp.Select)
            if sel is None:
                starred |= low_reads
                continue
            all_t, by_alias, has_src, saw_unk = _resolve_tables(sel)
            parent = star.parent
            if isinstance(parent, exp.Column) and parent.table:
                tkey = parent.table.lower()
                if tkey in by_alias:
                    starred |= by_alias[tkey]
                elif tkey in low_reads:
                    starred.add(tkey)
                else:
                    starred |= all_t
                    if not has_src or saw_unk:
                        starred |= low_reads
            else:
                starred |= all_t
                if not has_src or saw_unk:
                    starred |= low_reads

    return refs, starred


def _prune_schema_dict(schema_map: dict[str, dict[str, str]], read_tables: set[str],
                       refs: set[str], starred: set[str], threshold: int = _PRUNE_THRESHOLD
                       ) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    low_reads = {t.lower() for t in read_tables}
    for tname, cols in schema_map.items():
        tlow = tname.lower()
        if tlow not in low_reads or tlow in starred or len(cols) <= threshold:
            out[tname] = cols
            continue
        kept = {c: v for c, v in cols.items() if c.lower() in refs}
        if not kept:
            first = sorted(cols)[0]
            kept = {first: cols[first]}
        out[tname] = kept
    return out


def _prune_for_queries(queries: list[str], read_tables: set[str], user_schema: dict, manifest_schema: dict,
                       dialect: str | None, threshold: int = _PRUNE_THRESHOLD
                       ) -> tuple[dict, dict]:
    low_reads = {t.lower() for t in read_tables}
    needs_prune = any(
        t.lower() in low_reads and len(cols) > threshold
        for smap in (user_schema, manifest_schema)
        for t, cols in smap.items()
    )
    if not needs_prune:
        return user_schema, manifest_schema
    refs, starred = _collect_refs_and_stars(queries, read_tables, dialect)
    return (
        _prune_schema_dict(user_schema, read_tables, refs, starred, threshold),
        _prune_schema_dict(manifest_schema, read_tables, refs, starred, threshold),
    )


def _star_to_literal_for_inference(sql: str, declared_tables: set[str], dialect: str | None) -> str:
    """For inference only: `SELECT *` over tables whose columns are all declared becomes `SELECT 1`, so that
    infer_sql_schema does not refuse a star on a table the schema already knows."""
    import sqlglot
    from sqlglot import exp
    try:
        tree = sqlglot.parse_one(sql, read=dialect)
    except Exception:
        return sql
    changed = False
    for sel in tree.find_all(exp.Select):
        if not any(isinstance(p, exp.Star) for p in sel.expressions):
            continue
        tbls = [t for t in sel.find_all(exp.Table) if t.find_ancestor(exp.Select) is sel]
        if tbls and all(t.name.lower() in declared_tables for t in tbls):
            sel.set("expressions", [exp.Literal.number(1) if isinstance(p, exp.Star) else p for p in sel.expressions])
            changed = True
    return tree.sql(dialect=dialect) if changed else sql


def _build_model_schema(old_sql: str, new_sql: str, user_schema: dict, manifest_schema: dict, dialect: str | None,
                        pin_known: bool = False
                        ) -> tuple[dict[str, dict[str, str]], str, list[str]]:
    """Schema for old_sql and new_sql: per column user > manifest > inferred. Raises standalone.InferenceError."""
    needed = checkedits._reads(old_sql, dialect) | checkedits._reads(new_sql, dialect)
    user_low = {t.lower(): (t, {c.lower(): k for c, k in cols.items()}) for t, cols in user_schema.items()}
    man_low = {t.lower(): {c.lower(): k for c, k in cols.items()} for t, cols in manifest_schema.items()}
    known = {t for t in needed if t in user_low or t in man_low}
    # pin_known (a dbt catalog was given, so the listed columns are the warehouse's own): tables with known columns
    # are declared to the inference, which then expands `SELECT *` over them, and the star is not rewritten away
    pin = pin_known
    s_old = _star_to_literal_for_inference(old_sql, known, dialect) if known and not pin else old_sql
    s_new = _star_to_literal_for_inference(new_sql, known, dialect) if known and not pin else new_sql

    inferred: dict = {}
    notes: list[str] = []
    if not needed or any(t not in user_low for t in needed):
        pinned = {t: dict(man_low[t]) for t in known if t in man_low and man_low[t]} if pin else {}
        for t in known:
            if t in user_low:
                pinned[t] = dict(pinned.get(t, {}), **user_low[t][1])
        loose = {t for t, cols in pinned.items() if None in cols.values()}
        try:
            if not loose:
                raise standalone.InferenceError("")
            firm = {t: cols for t, cols in pinned.items() if t not in loose}
            inferred, notes = standalone.infer_sql_schema(s_old, s_new, dialect=dialect, declared=firm or None)
        except standalone.InferenceError:
            filled = {t: {c: k or "text" for c, k in cols.items()} for t, cols in pinned.items()}
            inferred, notes = standalone.infer_sql_schema(s_old, s_new, dialect=dialect, declared=filled or None)
    inf_low = {t.lower(): {c.lower(): k for c, k in cols.items()} for t, cols in inferred.items()}

    combined: dict[str, dict[str, str]] = {}
    used_declared = used_inferred = False
    for t in sorted(needed | set(inf_low)):
        u_entry = user_low.get(t)
        u_cols = u_entry[1] if u_entry else {}
        m_cols = man_low.get(t, {})
        i_cols = inf_low.get(t, {})
        merged: dict[str, str] = {}
        for c in sorted(set(i_cols) | set(m_cols) | set(u_cols)):
            if c in u_cols:
                merged[c], used_declared = u_cols[c], True
            elif m_cols.get(c) is not None:
                merged[c], used_declared = m_cols[c], True
            else:
                merged[c], used_inferred = i_cols.get(c) or "text", True
        if not merged:
            raise standalone.InferenceError(
                f"table {t} has no known or inferred columns. Pass --schema FILE (CREATE TABLE statements).")
        combined[u_entry[0] if u_entry else t] = merged
    source = "mixed" if used_declared and used_inferred else "declared" if used_declared else "inferred"
    return combined, source, notes


# Per-model time limit: each model's check gets this many seconds by default (0 = no limit). Large dbt projects
# (dbt_quickbooks, dbt_netsuite) had models that ran for over an hour and stalled the whole run.
DEFAULT_MODEL_TIMEOUT = 300.0
OUT_OF_TIME = "not checked: the time limit for the whole run was reached"


def _left(deadline: float | None, model_timeout: float) -> float:
    """Seconds the next check may take: the model's own limit, and no more than is left of the whole run's."""
    if deadline is None:
        return model_timeout
    left = max(deadline - time.time(), 0.001)   # 0 would mean "no limit"
    return min(model_timeout, left) if model_timeout else left


def _compare_model(old_sql: str, new_sql: str, schema: dict, inputs_source: str, notes: list[str],
                   dialect: str, max_cases: int, seed: int, constraints: dict | None = None, planner: bool = False,
                   require_coverage: bool = False, time_limit: float = 0) -> dict:
    from fixwitness.constraints import for_schema
    cons = for_schema(constraints, schema) if constraints else None
    try:
        # dbt consumers read columns by name: a model that lists the same columns in another order (a `select *`
        # expanded from the sorted schema) is not a difference, so output columns are matched by name
        rec = sqlequiv.check_equivalence(old_sql, new_sql, schema, dialect, dialect, max_cases, seed, False, None, True, cons or None,
                                         planner=planner, require_coverage=require_coverage, columns_by_name=True,
                                         time_limit=time_limit, literal_gate=True)
    except Exception as exc:
        return {"status": "UNVERIFIED", "reason_code": "UNSURE",
                "reason": f"the check failed: {type(exc).__name__}: {exc}", "inputs_source": inputs_source}
    if rec.get("time_limit_reached"):   # stopped at the limit: nothing is claimed, and it is not a crash either
        return {"status": "UNVERIFIED", "reason_code": "TIMEOUT", "reason": rec["detail"],
                "inputs_source": inputs_source}
    v = rec["verdict"]
    inferred = inputs_source in ("inferred", "mixed")
    if v == "equivalent":
        proved = bool(rec.get("static"))
        ev = "proved by static rewrite rules" if proved else "sampled on generated inputs"
        if inferred and not proved:
            ev += " (schema INFERRED from the SQL, not from your real tables; real column types might differ)"
        if rec.get("caveat"):   # PASS that holds only while the declared constraints hold
            ev += "; CAVEAT: " + rec["caveat"]
        out = {"status": "SAME", "proved": proved, "inputs": rec.get("inputs_run", 0), "evidence": ev,
               "inputs_source": inputs_source, "record": rec}
        if rec.get("caveat"):
            out.update(caveat=rec["caveat"], assumed_constraints=list(rec.get("assumed_constraints") or []),
                       illegal_counterexample=rec["illegal_counterexample"])
    elif v == "different":
        ce = rec["counterexample"]
        out = {"status": "DIFFERS", "reason": ce["why"] + (_INFERRED if inferred else ""), "input_tables": ce["tables"],
               "old_result": ce["old_result"], "new_result": ce["new_result"], "inputs": rec.get("inputs_run", 0),
               "inputs_source": inputs_source, "record": rec}
    elif v == "illegal_input":   # differs only on data that breaks a declared constraint: never a SAME, shown beside the legal run
        return {"status": "UNVERIFIED", "reason_code": "ILLEGAL_INPUT", "reason": rec["detail"], "inputs_source": inputs_source,
                "illegal_counterexample": rec["illegal_counterexample"], "inputs": rec.get("inputs_run", 0), "record": rec}
    elif v == "unverified" and (rec.get("coverage_gate") or {}).get("blockers"):
        return {"status": "UNVERIFIED", "reason_code": "COVERAGE",
                "reason": rec.get("detail", "not all changed parts were covered"),
                "inputs_source": inputs_source, "inputs": rec.get("inputs_run", 0), "record": rec}
    else:
        return {"status": "UNVERIFIED", "reason_code": "UNSURE",
                "reason": rec.get("detail", "the engine returned an error"), "inputs_source": inputs_source}
    if notes:
        out["schema_notes"] = notes
    return out


def _needs_undeclared_key(o: str, n: str, schema: dict, ce: dict, declared: dict | None, dialect: str) -> str | None:
    """A DIFFERS whose counterexample needs duplicate values in a join-key column that no constraint declares unique.

    Re-runs the counterexample with those duplicates removed (first row per value kept). If the two queries then agree,
    the divergence depends on a key that may well be unique in the real table, so the verdict is UNSURE (the caller says
    which column), never a DIFFERS. Returns the description, or None when the divergence does not depend on it."""
    import csv
    import io
    try:
        classes = sqlequiv.join_key_classes(schema, o, n, dialect=dialect)
        raw = {t: [{k: (v if v != "" else None) for k, v in r.items()} for r in csv.DictReader(io.StringIO(txt))]
               for t, txt in (ce.get("input_tables") or {}).items() if t in schema}
        tables = sqlequiv.coerce_sample_rows(raw, schema)
        declared_unique = {(t, tuple(cols)) for t, info in (declared or {}).items() for cols in info.get("unique", [])}
        dup: list[tuple[str, str]] = []
        # a column compared with a text value (status = 'paid') is a category, not a key that could be unique
        categories = {w.lower() for w in re.findall(r"(\w+)\)*\s*(?:=|<>|!=|(?:not\s+)?in\s*\()\s*'", f"{o} {n}", re.I)}
        equated: set = set()
        import sqlglot
        for q in (o, n):
            for tl, cl, tr, cr in sqlequiv._equated_base_columns(sqlglot.parse_one(q, read=dialect),
                                                                 {t.lower(): t for t in schema}, schema):
                equated |= {(tl, cl), (tr, cr)}
        for group in classes:
            # the column is unique in another table of the group: here it is a reference to it, and repeats are normal
            owned = {t for t, c in group if (t, (c,)) in declared_unique}
            for t, c in group:
                if t not in tables or (t, (c,)) in declared_unique or c.lower() in categories or (owned - {t}):
                    continue
                # two tables each having an `amount` column does not make it a key
                if (t, c) not in equated and not re.search(r"(id|key|code|number|_no)$", c, re.I):
                    continue
                vals = [r.get(c) for r in tables[t] if r.get(c) is not None]
                if len(vals) != len(set(map(repr, vals))):
                    dup.append((t, c))
        if not dup:
            return None
        reduced = {t: list(rows) for t, rows in tables.items()}
        for t, c in dup:
            seen: set = set()
            keep = []
            for r in reduced[t]:
                v = r.get(c)
                if v is not None:
                    if repr(v) in seen:
                        continue
                    seen.add(repr(v))
                keep.append(r)
            reduced[t] = keep
        ro, rn = sqlequiv._run(o, dialect, schema, reduced), sqlequiv._run(n, dialect, schema, reduced)
        if ro[0] != "ok" or rn[0] != "ok" or sqlequiv.compare(ro, rn, False) is not None:
            return None
        return ", ".join(f"{t}.{c}" for t, c in dup)
    except Exception:
        return None


def _changes_no_model_shows(raw0: dict, raw1: dict) -> list[dict]:
    """What the edit changed that comparing models cannot see: tests whose compiled SQL differs, and changed macros
    that no compiled node calls (a generic test nothing applies, a branch for another adapter, a run-only macro)."""
    def squash(text) -> str:
        return " ".join(re.sub(r"\{#.*?#\}|--[^\n]*", " ", text or "", flags=re.S).split())

    def row(name: str, path: str, reason: str) -> dict:
        return {"model": name, "path": path, "role": "edited", "status": "UNVERIFIED", "reason_code": "NOT_A_MODEL",
                "reason": reason}

    out = []
    old_nodes = raw0.get("nodes") or {}
    for uid, node in sorted((raw1.get("nodes") or {}).items()):
        if node.get("resource_type") != "test" or uid not in old_nodes:
            continue
        if squash(node.get("compiled_code")) != squash(old_nodes[uid].get("compiled_code")) \
                or (node.get("config") or {}).get("fail_calc") != (old_nodes[uid].get("config") or {}).get("fail_calc"):
            out.append(row(node.get("name") or uid, node.get("original_file_path") or "",
                           f"the compiled SQL or fail_calc of the test {node.get('name') or uid} changed (tests are not compared)"))
    macros0, macros1 = raw0.get("macros") or {}, raw1.get("macros") or {}
    changed = [uid for uid in sorted(set(macros0) & set(macros1))
               if squash(macros0[uid].get("macro_sql")) != squash(macros1[uid].get("macro_sql"))]
    if not changed:
        return out
    called: set = set()
    queue = [m for node in (raw1.get("nodes") or {}).values() for m in (node.get("depends_on") or {}).get("macros", [])]
    while queue:
        uid = queue.pop()
        if uid not in called:
            called.add(uid)
            queue.extend((macros1.get(uid, {}).get("depends_on") or {}).get("macros", []))
    for uid in changed:
        if uid not in called:
            name = macros1[uid].get("name") or uid
            out.append(row(name, macros1[uid].get("original_file_path") or "",
                           f"the macro {name} changed and nothing compiled here calls it"))
    return out


def on_postgres_requested(postgres_url: str | None, adapter: str) -> bool:
    from fixwitness import pgrun
    return bool(postgres_url) and pgrun.is_postgres(adapter)


_COUNT_END = "\n) AS dbt_internal_test"


def _count_over(fail_calc: str, body: str) -> str:
    return f"SELECT {fail_calc} AS failures FROM (\n{body}{_COUNT_END}"


def _test_rows(counted: str) -> str:
    """The test's own query, taken back out of the query that counts its failures."""
    return counted.split(" AS failures FROM (\n", 1)[1].removesuffix(_COUNT_END)


def _compare_tests(unseen: list, raw0: dict, raw1: dict, g0: dbtmode.Graph, g1: dbtmode.Graph, adapter: str,
                   user_schema: dict, constraints: dict, max_cases: int, seed: int, time_limit: float) -> list:
    """Compare what each changed dbt test counts as failures (its fail_calc over its query), old against new.
    Only a test found to differ gets a new row; agreement on generated rows does not clear a changed test."""
    def queries(raw: dict, g: dbtmode.Graph) -> dict:
        out = {}
        for node in (raw.get("nodes") or {}).values():
            if node.get("resource_type") == "test" and node.get("compiled_code"):
                sql = node["compiled_code"]
                for rel in sorted(g.relations, key=len, reverse=True):
                    sql = sql.replace(rel, '"' + g.relations[rel].replace('"', '""') + '"')
                fail_calc = (node.get("config") or {}).get("fail_calc") or "count(*)"
                body = sql.strip().rstrip(";")
                out[node.get("name")] = _count_over(fail_calc, body)
        return out

    old, new = queries(raw0, g0), queries(raw1, g1)
    bare0 = {m: dbtmode.bare_sql(g0, m) for m in g0.models}
    bare1 = {m: dbtmode.bare_sql(g1, m) for m in g1.models}
    manifest_schema = _declared_columns(raw0, raw1, g0, g1, adapter, include_models=False)
    out = []
    for row in unseen:
        name = row["model"]
        if name not in old or name not in new:
            out.append(row)
            continue
        result = {"model": name, "path": row["path"], "role": "edited test"}
        try:
            o = checkedits._inline(old[name], bare0, adapter, (name,))
            n = checkedits._inline(new[name], bare1, adapter, (name,))
            schema, src, notes = _build_model_schema(o, n, user_schema, manifest_schema, adapter, False)
            reasons = standalone.dialect_gate([o, n], adapter, schema) if adapter != "duckdb" else []
            if reasons:
                result.update(status="UNVERIFIED", reason_code="DIALECT", reason="; ".join(map(str, reasons)))
            else:
                result.update(_compare_model(o, n, schema, src, notes, adapter, max_cases, seed, constraints,
                                             time_limit=time_limit))
                result.pop("record", None)
                if result.get("status") == "DIFFERS":
                    result["reason"] = "the test reports a different failure count: " + result["reason"]
                else:   # the same count can come from other rows, which --store-failures saves and people read
                    o, n = (checkedits._inline(_test_rows(q[name]), b, adapter, (name,))
                            for q, b in ((old, bare0), (new, bare1)))
                    schema, src, notes = _build_model_schema(o, n, user_schema, manifest_schema, adapter, False)
                    rows = _compare_model(o, n, schema, src, notes, adapter, max_cases, seed, constraints,
                                          time_limit=time_limit)
                    rows.pop("record", None)
                    # other column names are a rewrite of the test's own helpers, not another answer
                    if rows.get("status") == "DIFFERS" and not rows["reason"].startswith("output column"):
                        result.update(rows, reason="the failure count is the same, but the rows the test returns "
                                                   "(what --store-failures saves) differ: " + rows["reason"])
        except (standalone.InferenceError, ValueError):
            result["status"] = "UNVERIFIED"
        out.append(result if result.get("status") == "DIFFERS" else row)
    return out


_FROZEN_NOW = "2024-03-15 12:34:56"
_CLOCK = ((re.compile(r"\b(?:now|get_current_timestamp|current_localtimestamp)\s*\(\s*\)|\bcurrent_timestamp\b(?:\s*\(\s*\))?|"
                      r"\b(?:localtimestamp)\b", re.I), f"CAST('{_FROZEN_NOW}' AS TIMESTAMP)"),
          (re.compile(r"\b(?:current_date\b(?:\s*\(\s*\))?|today\s*\(\s*\))", re.I), f"CAST('{_FROZEN_NOW[:10]}' AS DATE)"))


def _freeze_clock(sql: str) -> str:
    for pattern, value in _CLOCK:
        sql = pattern.sub(value, sql)
    return sql


def _empty_placeholders(sql: str, dialect: str) -> int:
    """How many `SELECT ... LIMIT 0` with no FROM the compiled SQL holds. Macros that look a table up in the database
    while dbt compiles (fivetran_utils.union_data and the like) write one when the table is not there, so it says the
    compile did not see the table, not that the model reads nothing."""
    if not re.search(r"\blimit\s+0\b", sql, re.IGNORECASE):
        return 0
    import sqlglot
    from sqlglot import exp
    try:
        trees = sqlglot.parse(sql, read=dialect)
    except sqlglot.errors.SqlglotError:
        return 0
    found = 0
    for tree in filter(None, trees):
        for select in tree.find_all(exp.Select):
            limit = select.args.get("limit")
            value = limit.args.get("expression") if isinstance(limit, exp.Limit) else None
            if (isinstance(value, exp.Literal) and value.this == "0"
                    and not (select.args.get("from") or select.args.get("from_"))):
                found += 1
    return found


def _not_checked(g0: dbtmode.Graph, g1: dbtmode.Graph, sampled_same: bool) -> list[str]:
    items: list[str] = []
    py = sorted(set(g0.skipped) | set(g1.skipped))
    if py:
        items.append("Python models are not executed or compared: " + ", ".join(py))
    items.append("dbt tests, hooks, grants, materializations and exposures/dashboards outside the repository")
    if sampled_same:
        items.append("SAME on sampled models means identical output on generated inputs, not a formal proof across all inputs")
    return items


def dbt_impact_dirs(state_dir: str | Path, target_dir: str | Path, **kw) -> dict:
    """Run dbt_impact from two dbt target directories (manifest.json required, catalog.json optional)."""
    s_dir, t_dir = Path(state_dir), Path(target_dir)
    old_manifest = s_dir / "manifest.json"
    new_manifest = t_dir / "manifest.json"
    if not old_manifest.is_file():
        raise FileNotFoundError(f"missing manifest.json: {old_manifest}")
    if not new_manifest.is_file():
        raise FileNotFoundError(f"missing manifest.json: {new_manifest}")
    old_catalog = s_dir / "catalog.json"
    new_catalog = t_dir / "catalog.json"
    return dbt_impact(
        old_manifest,
        new_manifest,
        old_catalog=old_catalog if old_catalog.is_file() else None,
        new_catalog=new_catalog if new_catalog.is_file() else None,
        **kw,
    )


def postgres_engine(postgres_url: str | None, old_manifest, new_manifest, old_catalog=None, new_catalog=None,
                    local: bool = False):
    """A function that opens the same Postgres engine (server and declared column types) dbt_impact runs on, or None
    without a server."""
    if not postgres_url:
        return None
    from fixwitness import pgrun
    g0, raw0 = _load_graph(old_manifest, None)
    g1, raw1 = _load_graph(new_manifest, None)
    types = _declared_types(merge_catalog(raw0, old_catalog), merge_catalog(raw1, new_catalog), g0, g1, include_models=local)
    return lambda: pgrun.engine(postgres_url, types)


@flag_uncompiled_changes
def dbt_impact(old_manifest: str | Path | dict, new_manifest: str | Path | dict,
               schema_text: str | None = None, dialect: str | None = None,
               max_cases: int = 200, seed: int = 1337, out_dir: str | None = None,
               old_project: str | Path | None = None, new_project: str | Path | None = None,
               render_failed: dict[str, str] | None = None,
               old_catalog: str | Path | dict | None = None, new_catalog: str | Path | dict | None = None,
               pin_known: bool | None = None, postgres_url: str | None = None,
               warehouse_rules: bool = False, planner: bool = False,
               require_coverage: bool = False, local: bool = False, model_timeout: float | None = None,
               only: set[str] | None = None, deadline: float | None = None) -> dict:
    """Downstream impact between two compiled dbt manifests, using generated source inputs.

    `model_timeout`: seconds each model's check may take (default DEFAULT_MODEL_TIMEOUT, 300; 0 = no limit). A model
    that reaches it is UNVERIFIED with reason_code TIMEOUT, and the rest of the run goes on.
    `deadline` (time.time() value): the end of the whole run. Models not answered by then are UNVERIFIED with reason_code
    TIMEOUT, and the answers reached until then are returned.

    `postgres_url` (off by default): for a Postgres project, run old and new on that Postgres server (see
    fixwitness.pgrun) instead of declining with "a DuckDB result has not been measured against it".
    `warehouse_rules` (off by default): for Snowflake and BigQuery, emulate the warehouse's NULL ordering, zero divisor
    and INT64 SUM rules and check ties both ways (see fixwitness.whrules) instead of declining for those reasons.
    `planner` (off by default): generate each model's inputs with the input planner, exactly as `sql-equiv --planner`
    (also reads CHECK bounds, foreign keys and integer widths from --schema). Combines with `warehouse_rules`.
    `require_coverage` (off by default): pass through to sqlequiv.check_equivalence and report gated models as
    UNVERIFIED with reason_code COVERAGE.
    `local` (off by default): check each changed model directly as dbt compiled it without inlining upstream models;
    read relations become base tables (with wide tables pruned above 40 columns) and downstream models are not re-checked.
    `only`: check just these models (names) of the ones that would be checked.
    Never raises on an invalid or incomplete manifest: returns status UNVERIFIED with a reason instead."""
    empty = dbtmode.Graph(adapter="duckdb")
    try:
        g0, raw0 = _load_graph(old_manifest, old_project)
        g1, raw1 = _load_graph(new_manifest, new_project)
    except Exception as exc:
        return {"status": "UNVERIFIED", "reason_code": "UNSURE",
                "reason": f"could not read dbt manifest: {type(exc).__name__}: {exc}",
                "models": [], "not_checked": _not_checked(empty, empty, False)}

    adapter = (dialect or g0.adapter or g1.adapter or "duckdb").lower()
    user_schema: dict = {}
    if schema_text and schema_text.strip():
        try:
            user_schema = sqlequiv.parse_schema(schema_text, adapter)
        except Exception as exc:
            return {"status": "UNVERIFIED", "reason_code": "NEEDS_SCHEMA",
                    "reason": f"could not parse --schema: {type(exc).__name__}: {exc}",
                    "models": [], "not_checked": _not_checked(g0, g1, False)}

    # declared constraints: the --schema file's PRIMARY KEY / UNIQUE / NOT NULL, plus the dbt tests (not_null, unique,
    # unique_combination_of_columns) that BOTH projects carry (reuses dbtmode's contract tracing, not a second model)
    from fixwitness import constraints as _cons
    declared = _cons.parse_constraints(schema_text, adapter, extended=bool(planner)) if schema_text and schema_text.strip() else {}
    project_tests = _cons.intersect(_cons.from_contracts(g0.contracts), _cons.from_contracts(g1.contracts))
    all_constraints = _cons.merge(declared, project_tests)

    failed_map: dict[str, str] = dict(render_failed or {})
    changed = dbtmode.changed_models(g0, g1)
    if not changed and failed_map:
        # Models that could not be rendered offline compile to a placeholder, so "nothing changed" proves nothing
        # about them (an edit to a macro, var or ephemeral model they read would be invisible).
        out = {"status": "UNVERIFIED", "reason_code": "RENDER_FAILED",
               "reason": "no rendered model changed, but " + ", ".join(sorted(failed_map)) + " could not be rendered offline, "
                         "so a change they read cannot be ruled out",
               "models": [{"model": m, "path": g1.paths.get(m) or g0.paths.get(m) or "", "role": "edited",
                           "status": "UNVERIFIED", "reason_code": "RENDER_FAILED", "reason": r}
                          for m, r in sorted(failed_map.items())],
               "not_checked": _not_checked(g0, g1, False)}
        if local:
            out["mode"] = "local"
        return out
    # new models have nothing to compare with, so they must not hide a change to an existing test
    unseen = [] if any(m in g0.models and m in g1.models for m in changed) else _changes_no_model_shows(raw0, raw1)
    if unseen and not on_postgres_requested(postgres_url, adapter):
        compared = _compare_tests(unseen, raw0, raw1, g0, g1, adapter, user_schema, all_constraints, max_cases, seed,
                                  _left(deadline, DEFAULT_MODEL_TIMEOUT if model_timeout is None else float(model_timeout)))
        if any(r["status"] == "DIFFERS" for r in compared):
            return _summarise(compared, g0, g1, [], local=local)
    if unseen:
        # "no model changed" says nothing about a test, or about a macro that nothing compiled here calls
        reason = "no dbt model's compiled SQL changed, but " + "; ".join(u["reason"] for u in unseen[:3])
        out = {"status": "UNVERIFIED", "reason_code": "NOT_A_MODEL", "reason": reason,
               "models": unseen, "not_checked": _not_checked(g0, g1, False)}
        if local:
            out["mode"] = "local"
        return out
    if not changed:
        out = {"status": "SAME", "reason": "no dbt model's compiled SQL changed between the two manifests",
               "models": [], "not_checked": _not_checked(g0, g1, False)}
        if local:
            out["mode"] = "local"
        return out

    def readers(g: dbtmode.Graph) -> dict[str, set[str]]:
        rd: dict[str, set[str]] = {m: set() for m in g.models}
        for m, deps in g.depends.items():
            for d in deps:
                rd.setdefault(d, set()).add(m)
        return rd

    rd0, rd1 = readers(g0), readers(g1)
    if local:
        sig0 = _model_source_sig(raw0)
        sig1 = _model_source_sig(raw1)
        targets = {}
        for m in changed:
            if m in g0.models and m in g1.models:
                s0, s1 = sig0.get(m), sig1.get(m)
                own_changed = True if (s0 is None or s1 is None or s0[0] != s1[0]) else (s0[1] != s1[1])
                targets[m] = "edited" if own_changed else "changed"
    else:
        targets = {m: "edited" for m in changed if m in g0.models and m in g1.models}
        todo, seen = list(changed), set(changed)
        while todo:
            cur = todo.pop()
            for r in rd0.get(cur, set()) | rd1.get(cur, set()):
                if r not in seen:
                    seen.add(r)
                    todo.append(r)
                    if r in g0.models and r in g1.models:
                        targets.setdefault(r, "downstream")

    if only is not None:
        targets = {m: role for m, role in targets.items() if m in only}
    # A model that one compile saw its table for and the other did not: comparing them would report a change that is
    # only in the database the two sides were compiled against. Everything reading it inherits that.
    unseen = {m: m for m in changed if m in g0.models and m in g1.models
              and _empty_placeholders(g0.models[m], adapter) != _empty_placeholders(g1.models[m], adapter)}
    q = list(unseen)
    while q and not local:
        cur = q.pop()
        for r in sorted(rd0.get(cur, set()) | rd1.get(cur, set())):
            if r not in unseen:
                unseen[r] = unseen[cur]
                q.append(r)

    # Transitively propagate render failures in both old and new dependency graphs.
    failed_closure: set[str] = set(failed_map.keys())
    q = list(failed_closure)
    while q:
        cur = q.pop()
        for r in rd0.get(cur, set()) | rd1.get(cur, set()):
            if r not in failed_closure:
                failed_closure.add(r)
                q.append(r)

    results: list[dict] = []
    for m in changed:
        # A deleted model's table or view is no longer built, so it is never SAME, even when no model in the project reads it
        # (dashboards, exposures and other tools outside the repository may).
        if m in g0.models and m not in g1.models:
            still = sorted(rd1.get(m, set()) | {x for x in rd0.get(m, set()) if x in g1.models})
            results.append({"model": m, "path": g0.paths.get(m, ""), "role": "deleted", "status": "DIFFERS",
                            "reason": ("model deleted but still read by " + ", ".join(still)) if still
                            else "model deleted: its table or view is no longer built (no model in the project reads it)"})

    for m in sorted(failed_map):
        if m not in targets and not (m in g0.models and m not in g1.models):
            results.append({
                "model": m,
                "path": g1.paths.get(m) or g0.paths.get(m) or "",
                "role": "edited",
                "status": "UNVERIFIED",
                "reason_code": "RENDER_FAILED",
                "reason": failed_map[m],
            })

    bare0 = {m: dbtmode.bare_sql(g0, m) for m in g0.models}
    bare1 = {m: dbtmode.bare_sql(g1, m) for m in g1.models}
    # types someone wrote down (--schema, data_type in yml), read before a catalog adds the built tables' types
    stated = _stated_columns(user_schema, _declared_types(raw0, raw1, g0, g1, include_models=local))
    merge_catalog(raw0, old_catalog)
    merge_catalog(raw1, new_catalog)
    if pin_known is None:   # a catalog lists the warehouse's own columns: trust them during inference
        pin_known = old_catalog is not None or new_catalog is not None
    manifest_schema = _declared_columns(raw0, raw1, g0, g1, adapter, include_models=local)

    from fixwitness import pgrun
    on_postgres = bool(postgres_url) and pgrun.is_postgres(adapter)
    with contextlib.ExitStack() as stack:
        if on_postgres:
            try:
                stack.enter_context(pgrun.engine(postgres_url, _declared_types(raw0, raw1, g0, g1, include_models=local)))
            except Exception as exc:
                return {"status": "UNVERIFIED", "reason_code": "UNSURE",
                        "reason": f"could not connect to --postgres-url: {type(exc).__name__}: {exc}",
                        "models": [], "not_checked": _not_checked(g0, g1, False)}
        _check_targets(targets, results, failed_map, failed_closure, bare0, bare1, g0, g1, adapter, user_schema,
                       manifest_schema, all_constraints, max_cases, seed, out_dir, on_postgres, warehouse_rules,
                       pin_known, planner=planner, require_coverage=require_coverage, local=local,
                       model_timeout=DEFAULT_MODEL_TIMEOUT if model_timeout is None else float(model_timeout), unseen=unseen,
                       stated=stated, deadline=deadline, seeds=_seed_columns(g0, g1, adapter))
    _refuse_command_dependent(results, raw0, raw1, g0, g1, rd0, rd1)
    typed = _declared_types(raw0, raw1, g0, g1, include_models=local)
    # a 32-bit column stores 0.1 as 0.10000000149, so a value cast to it is not the value the check ran on
    narrow = {"real", "float4"} | ({"float"} if adapter == "duckdb" else set())
    for r in results:   # every column of the counterexample has a type the project or its catalog states, and can hold its values
        if r.get("input_tables"):
            r["typed_inputs"] = all(typed.get(t.lower(), {}).get(c.strip('"').lower(), "real").lower() not in narrow
                                    for t, text in r["input_tables"].items() for c in text.split("\n", 1)[0].split(","))
    return _summarise(results, g0, g1, changed, local=local)


def _refuse_command_dependent(results: list, raw0: dict, raw1: dict, g0, g1, rd0: dict, rd1: dict) -> None:
    """A changed model that branches on `flags.WHICH` renders one way under `dbt compile`, which is what is compared,
    and another under `dbt run`, which is what gets built. It and everything that reads it get no verdict."""
    def sources(raw: dict) -> dict[str, str]:
        macros = raw.get("macros") or {}
        return {n.get("name"): dbtmode.command_dependent_source(n, macros) for n in (raw.get("nodes") or {}).values()
                if n.get("resource_type") == "model" and (n.get("config") or {}).get("materialized") != "ephemeral"}

    sig0, sig1 = sources(raw0), sources(raw1)
    todo = [m for m in set(sig0) | set(sig1) if sig0.get(m) != sig1.get(m)
            and any(sig.get(m) and m not in g.run_rendered for sig, g in ((sig0, g0), (sig1, g1)))]
    reached = {m: m for m in todo}
    while todo:
        cur = todo.pop()
        for reader in rd0.get(cur, set()) | rd1.get(cur, set()):
            if reader not in reached:
                reached[reader] = reached[cur]
                todo.append(reader)
    for row in results:
        source = reached.get(row["model"])
        if source and row.get("status") in ("SAME", "DIFFERS"):
            for key in ("record_path", "replay", "proved", "evidence", "counterexample"):
                row.pop(key, None)
            row.update(status="UNVERIFIED", reason_code="COMMAND_DEPENDENT",
                       reason=f"{source} branches on the dbt command (flags.WHICH) and the change touches it: the SQL "
                              "`dbt compile` renders is not the SQL `dbt run` builds, so the two are not comparable")


def _never_null(sql: str, dialect: str | None) -> set[str]:
    """Output columns a model cannot return NULL in, whatever its inputs: COALESCE with a constant, COUNT, a constant,
    a CASE whose every branch is one, also passed through CTEs that do not join. Anything else is not claimed."""
    import sqlglot
    from sqlglot import exp

    def sure(e, select, ctes, depth) -> bool:
        while isinstance(e, (exp.Alias, exp.Paren, exp.Lower, exp.Upper, exp.Trim, exp.Cast)) \
                and not isinstance(e, exp.TryCast):
            e = e.this
        if isinstance(e, (exp.Literal, exp.Boolean, exp.Count)):
            return True
        if isinstance(e, exp.Coalesce):
            return any(sure(a, select, ctes, depth) for a in [e.this, *e.expressions])
        if isinstance(e, exp.Case):
            other = e.args.get("default")
            return other is not None and all(sure(x, select, ctes, depth)
                                            for x in [other, *(i.args.get("true") for i in e.args.get("ifs") or [])])
        if isinstance(e, exp.Column) and not isinstance(e.this, exp.Star):
            return e.name.lower() in columns(passed(select, ctes), ctes, depth + 1, {e.name.lower()})
        return False

    def passed(select, ctes):
        """The CTE or derived table a join-free SELECT reads, else None (a physical table, a join)."""
        frm = select.args.get("from_") or select.args.get("from")
        if frm is None or select.args.get("joins"):
            return None
        src = frm.this
        if isinstance(src, exp.Subquery):
            return src.this
        if isinstance(src, exp.Table) and not src.db:
            return ctes.get(src.name.lower())
        return None

    def columns(select, ctes, depth, wanted=None) -> set[str]:
        if not isinstance(select, exp.Select) or depth > 8:
            return set()
        if select.args.get("group") and any(select.args["group"].args.get(k) for k in ("rollup", "cube", "grouping_sets")):
            return set()
        with_ = select.args.get("with_") or select.args.get("with")
        if with_ is not None:
            ctes = {**ctes, **{c.alias_or_name.lower(): c.this for c in with_.expressions}}
        out: set[str] = set()
        star = False
        for proj in select.expressions:
            if isinstance(proj, exp.Star):
                star = True
                continue
            name = proj.alias_or_name.lower()
            if (wanted is None or name in wanted) and sure(proj, select, ctes, depth):
                out.add(name)
        if star and len(select.expressions) == 1:
            out |= columns(passed(select, ctes), ctes, depth + 1, wanted)
        return out

    try:
        return columns(sqlglot.parse_one(sql.strip().rstrip(";"), read=dialect), {}, 0)
    except Exception:
        return set()


def _with_upstream_not_null(constraints: dict | None, reads: set[str], bare0: dict, bare1: dict, schema: dict,
                            dialect: str) -> dict | None:
    """The direct check feeds a model made-up rows of the models it reads: leave out NULLs those models cannot produce."""
    out = dict(constraints or {})
    by_low = {m.lower(): m for m in bare1}
    for t in reads:
        m = by_low.get(t.lower())
        if m is None or m not in bare0:
            continue
        sure = _never_null(bare0[m], dialect) & _never_null(bare1[m], dialect)
        have = {c.lower(): c for c in schema.get(t, {})}
        cols = [have[c] for c in sorted(sure) if c in have]
        if cols:
            info = dict(out.get(t) or {"not_null": [], "unique": [], "primary_key": None})
            info["not_null"] = list(dict.fromkeys([*info.get("not_null", []), *cols]))
            out[t] = info
    return out or constraints


def _statement_tokens(sql: str, dialect: str) -> list | None:
    """The query's tokens as written, without comments, spacing and the optional OUTER and INNER of a join.
    None when the text cannot be read that way."""
    import sqlglot
    if "/*!" in sql:   # MySQL runs what is inside these comments
        return None
    try:
        tokens = sqlglot.Dialect.get_or_raise(dialect).tokenize(sql)
    except Exception:
        return None
    words = [sql[t.start:t.end + 1] for t in tokens]
    upper = [w.upper() for w in words]
    out = []
    for i, word in enumerate(words):
        after = upper[i + 1] if i + 1 < len(words) else ""
        before = upper[i - 1] if i else ""
        if after == "JOIN" and (upper[i] == "INNER" or upper[i] == "OUTER" and before in ("LEFT", "RIGHT", "FULL")):
            continue
        out.append(upper[i] if upper[i] in ("LEFT", "RIGHT", "FULL", "JOIN") else word)
    return out


def _check_targets(targets, results, failed_map, failed_closure, bare0, bare1, g0, g1, adapter, user_schema,
                   manifest_schema, all_constraints, max_cases, seed, out_dir, on_postgres, warehouse_rules=False,
                   pin_known=False, planner=False, require_coverage=False, local=False, model_timeout: float = 0,
                   unseen: dict[str, str] | None = None, stated: set | None = None,
                   deadline: float | None = None, seeds: dict | None = None) -> None:
    from fixwitness import dbtworker
    changed_now = [m for m in targets if targets[m] != "downstream"]
    started = len(results)
    check = dict(bare0=bare0, bare1=bare1, adapter=adapter, user_schema=user_schema, manifest_schema=manifest_schema,
                 all_constraints=all_constraints, max_cases=max_cases, seed=seed, out_dir=out_dir,
                 on_postgres=on_postgres, warehouse_rules=warehouse_rules, pin_known=pin_known, planner=planner,
                 require_coverage=require_coverage, local=local, model_timeout=model_timeout, stated=stated,
                 deadline=deadline, seeds=seeds)
    alone = not (on_postgres or warehouse_rules)
    # the changed models first: a model downstream may take its answer from theirs
    for downstream in (False, True):
        todo = []
        for m in sorted(name for name in targets if (targets[name] == "downstream") == downstream):
            row: dict = {"model": m, "path": g1.paths.get(m) or g0.paths.get(m) or "", "role": targets[m]}
            if local:
                row["mode"] = "local"
                row["reads"] = []
            results.append(row)
            if m in failed_closure:
                reason = failed_map.get(m) or "upstream model failed to render"
                row.update(status="UNVERIFIED", reason_code="RENDER_FAILED", reason=reason)
                continue
            if targets[m] == "downstream" and not local and not failed_map and not (unseen and m in unseen):
                carried = _carried_row([r for r in results if r["model"] in changed_now or r.get("role") == "deleted"],
                                       changed_now)
                if carried:
                    row.update(carried)
                    continue
            if unseen and m in unseen:
                src_model = unseen[m]
                row.update(status="UNVERIFIED", reason_code="MISSING_RELATION" if src_model == m else "UPSTREAM_MISSING_RELATION",
                           reason=(f"one version of {src_model} compiled to an empty `select ... limit 0` and the other did "
                                   "not: a macro did not find its table in the database dbt compiled against (for example a "
                                   "schema or source setting that differs between the two versions). Build both versions' "
                                   "sources there, or pass --state with a saved target/ folder of the base."))
                continue
            todo.append((row, m, targets[m]))
        dbtworker.run(_check_one, todo, check, alone)
    results[started:] = sorted(results[started:], key=lambda r: r["model"])


def _check_one(row: dict, m: str, role: str, *, bare0: dict, bare1: dict, adapter: str, user_schema: dict,
               manifest_schema: dict, all_constraints, max_cases: int, seed: int, out_dir, on_postgres: bool,
               warehouse_rules: bool, pin_known: bool, planner: bool, require_coverage: bool, local: bool,
               model_timeout: float, stated: set | None = None, deadline: float | None = None,
               seeds: dict | None = None) -> dict:
    """Compare one model's old and new SQL and write the answer into `row`."""
    from fixwitness import whrules
    try:
        if local:
            o = bare0[m]
            n = bare1[m]
            needed = checkedits._reads(o, adapter) | checkedits._reads(n, adapter)
            row["reads"] = sorted(needed)
        else:
            try:
                o = checkedits._inline(bare0[m], bare0, adapter, (m,))
                n = checkedits._inline(bare1[m], bare1, adapter, (m,))
            except ValueError as exc:
                msg = str(exc)
                row.update(status="UNVERIFIED", reason_code="TOO_DEEP" if ("deeper than" in msg or "cycle" in msg) else "UNSURE",
                           reason=msg)
                return row
        if " ".join(o.split()) == " ".join(n.split()):
            row["same_columns"] = True
            same_reason = "identical compiled SQL" if local else "identical after inlining upstream models"
            row.update(status="SAME", reason=same_reason, proved=True, inputs=0,
                       evidence="identical statement")
            return row
        tokens = _statement_tokens(o, adapter)
        if tokens is not None and tokens == _statement_tokens(n, adapter):
            row["same_columns"] = True
            row.update(status="SAME", proved=True, inputs=0, evidence="identical statement",
                       reason="the same query: only comments, spacing or an optional join keyword differ")
            return row
        if deadline is not None and time.time() >= deadline:
            row.update(status="UNVERIFIED", reason_code="TIMEOUT", reason=OUT_OF_TIME)
            return row
        try:
            if local:
                u_schema, m_schema = _prune_for_queries([o, n], needed, user_schema, manifest_schema, adapter)
            else:
                u_schema, m_schema = user_schema, manifest_schema
            try:
                schema, src, notes = _build_model_schema(o, n, u_schema, m_schema, adapter, pin_known)
            except standalone.InferenceError as exc:
                if "is not deterministic" in str(exc) and (_freeze_clock(o) != o or _freeze_clock(n) != n):
                    o, n = _freeze_clock(o), _freeze_clock(n)   # the same moment for both: only the edit differs
                    schema, src, notes = _build_model_schema(o, n, u_schema, m_schema, adapter, pin_known)
                    notes = [*notes, f"the clock (now(), current_date) was fixed at {_FROZEN_NOW} for both versions"]
                else:
                    reads = checkedits._reads(o, adapter) | checkedits._reads(n, adapter)
                    if not reads & (seeds or {}).keys():
                        raise
                    try:
                        schema, src, notes = _build_model_schema(
                            o, n, u_schema, _with_seed_columns(m_schema, seeds, stated or set(), reads), adapter, True)
                    except standalone.InferenceError:
                        raise exc from None
                    notes = [*notes, "the columns of the seeds were read from their files"]
            constraints = _with_upstream_not_null(all_constraints, set(schema), bare0, bare1, schema, adapter) \
                if local else all_constraints
        except standalone.InferenceError as exc:
            row.update(status="UNVERIFIED", reason_code="NEEDS_SCHEMA", reason=str(exc))
            return row
        rules = None
        if adapter != "duckdb" and not on_postgres:   # on_postgres: run on Postgres itself, nothing to transfer
            reasons = standalone.dialect_gate([o, n], adapter, schema)
            if reasons and warehouse_rules and whrules.applies(adapter) and \
                    all(whrules.liftable(str(r), adapter) for r in reasons):
                variants = standalone._null_order_variants(o, n, adapter)
                if variants:
                    o, n = variants[0][1], variants[0][2]   # the warehouse's own NULL position written on every key
                    rules = adapter
                elif standalone._NULL_ORDER_REASON not in reasons:
                    rules = adapter                          # NULL positions already written by the user
            if reasons and rules is None:
                row.update(status="UNVERIFIED", reason_code="DIALECT", reason="; ".join(dict.fromkeys(map(str, reasons))))
                return row
        with whrules.emulating(rules) if rules else contextlib.nullcontext():
            res = _compare_model(o, n, schema, src, notes, adapter, max_cases, seed, constraints,
                                      planner=planner, require_coverage=require_coverage,
                                      time_limit=_left(deadline, model_timeout))
            if rules and whrules.tie_sensitive([o, n], adapter):
                rec_f = res.get("record")
                with whrules.reversed_rows():
                    back = _compare_model(o, n, schema, src, notes, adapter, max_cases, seed, constraints,
                                      planner=planner, require_coverage=require_coverage,
                                      time_limit=_left(deadline, model_timeout))
                res = whrules.judge_two_orders(res, back)
                if rec_f is not None and res.get("status") in ("SAME", "DIFFERS"):
                    res["record"] = rec_f
            if rules and res.get("status") == "SAME" and not res.get("proved"):
                changed_type = whrules.exact_float_change(o, n, schema, adapter, seed)
                if changed_type:
                    res = {"status": "DIFFERS", "reason": changed_type, "inputs_source": src,
                           "inputs": res.get("inputs", 0)}
            if rules and res.get("status") in ("SAME", "DIFFERS"):
                res["warehouse_rules"] = (f"{adapter} rules emulated on DuckDB: NULL position of every ORDER BY key, "
                                          "zero divisor raises an error" + (", INT64 SUM overflow raises an error"
                                                                            if adapter == "bigquery" else "")
                                          + ("; ties checked with rows as generated and reversed"
                                             if res.get("tie_order_runs") else ""))
            if res["status"] == "DIFFERS":
                key = _needs_undeclared_key(o, n, schema, res, all_constraints, adapter)
                if key:
                    res.update(status="UNVERIFIED", reason_code="UNDECLARED_KEY",
                               reason=f"the difference needs duplicate values in {key}, which no schema or dbt test declares "
                                      "unique. If that column is a key in your real table this is not a change; declare it "
                                      "(--schema with PRIMARY KEY/UNIQUE, or a dbt unique test) to settle it. First difference: "
                                      + res["reason"])
        if res["status"] == "SAME" and not res.get("proved"):
            res = _check_cast_inputs(res, o, n, schema, src, notes, adapter, max_cases, seed, constraints,
                                     stated or set(), _left(deadline, model_timeout))
        rec = res.pop("record", None)
        row.update(res)
        if res["status"] == "SAME" and role != "downstream":
            row["same_columns"] = _same_columns(o, n, schema, adapter, on_postgres)
        if rec is not None and (res["status"] == "DIFFERS" or res.get("reason_code") == "ILLEGAL_INPUT") and out_dir:
            d = Path(out_dir)
            d.mkdir(parents=True, exist_ok=True)
            rp = d / f"dbt-impact-{m}.json"
            from fixwitness.proofenvelope import add
            rp.write_text(json.dumps(add(rec, proof_path=rp), indent=2, default=repr), encoding="utf-8")
            row["record_path"] = str(rp)
            row["replay"] = f"fixwitness sql-equiv --replay {rp}"
    except Exception as exc:
        row.update(status="UNVERIFIED", reason_code="UNSURE", reason=f"{type(exc).__name__}: {exc}")
    if on_postgres and row.get("status") in ("SAME", "DIFFERS") and not row.get("proved"):
        row["engine"] = "postgres"
        note = "run on Postgres (--postgres-url), not translated to DuckDB"
        if row.get("evidence"):
            row["evidence"] += "; " + note
        else:
            row["engine_note"] = note
    return row


def _stated_columns(user_schema: dict, declared: dict) -> set:
    """(table, column) pairs, lower case, whose type --schema or a data_type in the project states."""
    return {(t.lower(), c.lower()) for part in (user_schema, declared) for t, cols in part.items() for c in cols}


def _check_cast_inputs(res: dict, o: str, n: str, schema: dict, src: str, notes: list, adapter: str, max_cases: int,
                       seed: int, constraints, stated: set, time_limit: float) -> dict:
    """"Same" stands for a new cast to text only if it holds with a column of unstated type loaded as an integer."""
    other, retyped = casttypes.retyped_schema(o, n, schema, adapter, stated)
    if not retyped:
        return res
    again = _compare_model(o, n, other, src, notes, adapter, max_cases, seed, constraints, time_limit=time_limit)
    if again["status"] == "SAME":
        return res
    return {"status": "UNVERIFIED", "reason_code": "UNSTATED_TYPE", "inputs_source": src,
            "inputs": res.get("inputs", 0), "reason": casttypes.unsettled(retyped, again.get("reason"))}


CARRIED_REASON = ("not run: every changed model ({}) gives the same result with the same columns and types, so the "
                  "models that read them read the same rows")


def _same_columns(old_sql: str, new_sql: str, schema: dict, adapter: str, on_postgres: bool) -> bool:
    """Both queries return the same column names, types and order. A model that reads them can depend on all three."""
    try:
        if on_postgres:
            from fixwitness import pgrun
            return pgrun.output_columns(old_sql, schema) == pgrun.output_columns(new_sql, schema)
        from fixwitness.equiv.sql_adapter import output_columns
        return output_columns(old_sql, adapter, schema) == output_columns(new_sql, adapter, schema)
    except Exception:
        return False


def _carried_row(edited: list, changed: list) -> dict | None:
    """The answer for a model downstream of the change when it follows from the changed models' own: all of them SAME
    with the same columns. None when it has to be run."""
    if not changed or {r["model"] for r in edited} != set(changed) \
            or not all(r.get("status") == "SAME" and r.get("same_columns") for r in edited):
        return None
    reason = CARRIED_REASON.format(", ".join(sorted(changed)))
    proved = all(r.get("proved") for r in edited)
    out = {"status": "SAME", "reason": reason, "evidence": reason, "proved": proved, "inputs": 0, "carried": True}
    caveats = [r["caveat"] for r in edited if r.get("caveat")]
    if caveats:
        out["caveat"] = "; ".join(caveats)
    return out


def carry_same(res: dict) -> None:
    """After a changed model got its answer from a second check: give the same answer to the models downstream that
    got none."""
    rows = res.get("models") or []
    edited = [r for r in rows if r.get("role") != "downstream"]
    carried = _carried_row(edited, [r["model"] for r in edited])
    if not carried:
        return
    for r in rows:
        if r.get("role") == "downstream" and r.get("status") == "UNVERIFIED" \
                and r.get("reason_code") in ("UNSURE", "TIMEOUT", "NEEDS_SCHEMA", "DIALECT", "TOO_DEEP"):
            r.pop("reason_code")
            r.update(carried)
    statuses = {r["status"] for r in rows}
    res["status"] = "DIFFERS" if "DIFFERS" in statuses else ("UNVERIFIED" if "UNVERIFIED" in statuses else "SAME")


def _summarise(results: list, g0: dbtmode.Graph, g1: dbtmode.Graph, changed, local: bool = False) -> dict:
    not_checked = _not_checked(g0, g1, any(r.get("status") == "SAME" and not r.get("proved") for r in results))
    added = sorted(m for m in changed if m in g1.models and m not in g0.models)
    if added:   # no old version to compare: say so rather than let the summary read as if they were checked
        not_checked.append("new models (no old version to compare): " + ", ".join(added))
    if not results:
        py = sorted(set(g0.skipped) | set(g1.skipped))
        if py:
            out = {"status": "UNVERIFIED", "reason_code": "PYTHON_MODEL",
                   "reason": "only Python models were skipped and no SQL models could be compared: " + ", ".join(py),
                   "models": [], "not_checked": not_checked}
        else:
            out = {"status": "SAME", "reason": "no edited model has an old version to compare and no existing model is downstream of an edit",
                   "models": [], "not_checked": not_checked}
        if local:
            out["mode"] = "local"
        return out

    order = {"DIFFERS": 0, "UNVERIFIED": 1, "SAME": 2}
    results.sort(key=lambda r: (order.get(r["status"], 3), r["role"] != "edited", r["model"]))
    statuses = {r["status"] for r in results}
    overall = "DIFFERS" if "DIFFERS" in statuses else ("UNVERIFIED" if "UNVERIFIED" in statuses else "SAME")
    out = {"status": overall, "models": results, "not_checked": not_checked}
    if local:
        out["mode"] = "local"
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="fixwitness dbt-impact", description="Check downstream dbt impact from compiled manifests.")
    p.add_argument("--base-manifest", default=None, help="the old compiled manifest.json")
    p.add_argument("--manifest", default=None, help="the new compiled manifest.json")
    p.add_argument("--state", default=None, metavar="DIR",
                   help="the old dbt target/ directory (manifest.json required, catalog.json optional)")
    p.add_argument("--target-dir", default=None, metavar="DIR",
                   help="with --state: the new dbt target/ directory (default: target)")
    p.add_argument("--old-project", default=None, help="the old dbt project directory")
    p.add_argument("--new-project", default=None, help="the new dbt project directory")
    p.add_argument("--old-catalog", default=None, help="optional old catalog.json")
    p.add_argument("--new-catalog", default=None, help="optional new catalog.json")
    p.add_argument("--base-catalog", default=None, help="with --base-manifest/--manifest only: the old catalog.json "
                   "(dbt docs generate); also pins tables whose columns it lists during schema inference")
    p.add_argument("--catalog", default=None, help="with --base-manifest/--manifest only: the new catalog.json")
    p.add_argument("--schema", default=None, help="optional CREATE TABLE file for the source tables")
    p.add_argument("--dialect", default=None, help="override the dialect (default: the manifest's adapter_type)")
    p.add_argument("--max-cases", type=int, default=200)
    p.add_argument("--seed", type=int, default=1337)
    p.add_argument("--out", default=None, help="directory for counterexample proof records")
    p.add_argument("--postgres-url", default=None, metavar="URL",
                   help="Postgres projects only: run old and new on this Postgres server (postgres://USER@HOST:PORT/DB; "
                        "password in PGPASSWORD, never in the URL) instead of declining; inputs go in TEMP tables that "
                        "are rolled back (off by default)")
    p.add_argument("--warehouse-rules", action="store_true",
                   help="Snowflake and BigQuery only: when the only reasons for no verdict are NULL ordering, ties "
                        "(QUALIFY or a window ORDER BY), a possible zero divisor or a BigQuery SUM overflow, emulate the "
                        "warehouse's rule on DuckDB and check ties both ways instead of declining (off by default)")
    p.add_argument("--planner", action="store_true",
                   help="generate inputs with the input planner, as `fixwitness sql-equiv --planner` does (off by default; "
                        "experimental). Can be used together with --warehouse-rules")
    p.add_argument("--unit-tests", default=None, metavar="DIR",
                   help="write a dbt unit test (fixwitness_<model>.yml) into DIR for every DIFFERS model: the "
                        "counterexample's rows as given, the old model's output as expected, so it fails on the edit. "
                        "Needs --manifest to name the model's dbt inputs")
    p.add_argument("--model-timeout", type=float, default=None, metavar="SECONDS",
                   help=f"seconds each model's check may take before it is reported as TIMEOUT (default "
                        f"{DEFAULT_MODEL_TIMEOUT:g}; 0 = no limit)")
    p.add_argument("--local", action="store_true",
                   help="check each changed model as dbt compiled it without inlining upstream models; downstream models "
                        "are not re-checked (off by default)")
    p.add_argument("--require-coverage", action="store_true",
                   help="never report a model as SAME unless every changed part was exercised and runs the same on this "
                        "engine; otherwise UNVERIFIED with reason_code COVERAGE (off by default)")
    p.add_argument("--json", action="store_true", dest="as_json")
    a = p.parse_args(argv)
    if a.state is not None and (a.base_manifest or a.manifest):
        p.error("--state cannot be combined with --base-manifest or --manifest")
    schema_text = Path(a.schema).read_text(encoding="utf-8") if a.schema else None
    records = tempfile.TemporaryDirectory(prefix="fixwitness_records_") if a.unit_tests and not a.out else None
    if records is not None:   # dbtunit reads each proof record (schema, dialect); they are removed after
        a.out = records.name
    if a.state is not None:
        target_dir = a.target_dir if a.target_dir is not None else "target"
        try:
            res = dbt_impact_dirs(
                a.state,
                target_dir,
                schema_text=schema_text,
                dialect=a.dialect,
                max_cases=a.max_cases,
                seed=a.seed,
                out_dir=a.out,
                postgres_url=a.postgres_url,
                warehouse_rules=a.warehouse_rules,
                planner=a.planner,
                local=a.local,
                model_timeout=a.model_timeout,
            )
        except FileNotFoundError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
    elif a.old_project or a.new_project or a.old_catalog or a.new_catalog:
        from fixwitness.dbtproject import dbt_impact_projects
        res = dbt_impact_projects(
            old_project=a.old_project,
            new_project=a.new_project,
            old_manifest=a.base_manifest,
            new_manifest=a.manifest,
            dialect=a.dialect,
            old_catalog=a.old_catalog,
            new_catalog=a.new_catalog,
            schema_text=schema_text,
            max_cases=a.max_cases,
            seed=a.seed,
            out_dir=a.out,
            postgres_url=a.postgres_url,
            warehouse_rules=a.warehouse_rules,
            planner=a.planner,
            model_timeout=a.model_timeout,
            require_coverage=a.require_coverage,
        )
    else:
        if not a.base_manifest or not a.manifest:
            p.error("--base-manifest and --manifest are required unless --old-project/--new-project are provided")
        res = dbt_impact(a.base_manifest, a.manifest, schema_text=schema_text, dialect=a.dialect,
                         max_cases=a.max_cases, seed=a.seed, out_dir=a.out,
                         old_catalog=a.base_catalog or a.catalog, new_catalog=a.catalog or a.base_catalog,
                         postgres_url=a.postgres_url, warehouse_rules=a.warehouse_rules,
                         planner=a.planner, require_coverage=a.require_coverage, local=a.local,
                         model_timeout=a.model_timeout)
    if a.unit_tests:
        from fixwitness import dbtunit
        engine = (postgres_engine(a.postgres_url, a.base_manifest, a.manifest, a.base_catalog or a.catalog,
                                  a.catalog or a.base_catalog, a.local) if a.base_manifest and a.manifest else None)
        dbtunit.from_cli(res, a.base_manifest, a.manifest, a.unit_tests, records, engine)
    if a.as_json:
        print(json.dumps(res, indent=2, default=repr))
    else:
        print(f"dbt-impact: {res['status']}")
        if res.get("mode") == "local":
            print("local mode: each changed model checked against the tables it reads; downstream models not re-checked")
        if res.get("reason"):
            print(res["reason"])
        for r in res.get("models", []):
            code = f" [{r['reason_code']}]" if r.get("reason_code") else ""
            src = f" ({r['inputs_source']})" if r.get("inputs_source") else ""
            print(f"- {r['status']}{code}: {r['model']} ({r['role']}){src} - {r.get('reason') or r.get('evidence', '')}")
            if r.get("unit_test") or r.get("unit_test_skipped"):
                print(f"  dbt unit test: {r['unit_test']}" if r.get("unit_test") else
                      f"  no dbt unit test: {r['unit_test_skipped']}")
        if res.get("not_checked"):
            print("Not checked: " + "; ".join(res["not_checked"]) + ".")
    return 0 if res["status"] == "SAME" else (1 if res["status"] == "DIFFERS" else 2)


if __name__ == "__main__":
    sys.exit(main())
