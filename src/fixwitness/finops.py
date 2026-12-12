"""Execution-backed FinOps warning checks (CROSS_PRODUCT, FAN_OUT, DROPPED_PARTITION_FILTER).

Measures operator row counts from DuckDB JSON profiling on executed inputs. Warnings are
advisory only and never change equivalence verdicts, statuses, proof records, or exit codes.
"""
from __future__ import annotations

import csv
import io
import json
import re

from fixwitness.equiv.sql_adapter import _EMPTY
from fixwitness.sql import SqlError, _connect, load_tables, prepare

_JOIN_TYPES = {
    "HASH_JOIN",
    "NESTED_LOOP_JOIN",
    "PIECEWISE_MERGE_JOIN",
    "BLOCKWISE_NL_JOIN",
    "IE_JOIN",
    "ASOF_JOIN",
    "LEFT_DELIM_JOIN",
    "RIGHT_DELIM_JOIN",
}
_NL_JOIN_TYPES = {"NESTED_LOOP_JOIN", "BLOCKWISE_NL_JOIN"}
_SCAN_TYPES = {"TABLE_SCAN", "SEQ_SCAN"}


def _op_type(op: dict) -> str:
    raw = op.get("operator_type") if isinstance(op.get("operator_type"), str) else op.get("type")
    return raw.strip().upper() if isinstance(raw, str) else ""


def _op_rows(op: dict) -> int | None:
    for key in ("operator_cardinality", "intermediate_rows"):
        val = op.get(key)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return int(val)
    return None


def _walk_ops(profile_doc) -> list[dict]:
    if not isinstance(profile_doc, dict):
        return []
    roots = profile_doc.get("operator") or profile_doc.get("children") or []
    if isinstance(roots, dict):
        roots = [roots]
    if not isinstance(roots, list):
        return []
    out: list[dict] = []
    stack = [n for n in roots if isinstance(n, dict)]
    while stack:
        node = stack.pop()
        out.append(node)
        children = node.get("children")
        if isinstance(children, list):
            stack.extend(c for c in reversed(children) if isinstance(c, dict))
    return out


def _profile_query(sql: str, dialect: str | None, schema: dict[str, dict[str, str]],
                   tables: dict[str, list[dict]], notes: list[str] | None = None) -> dict | None:
    """Execute `sql` on DuckDB using the same table-loading path as sql_adapter.execute and return profiling JSON."""
    texts: dict[str, str] = {}
    for t, cols in schema.items():
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(list(cols))
        for row in tables.get(t, []):
            vals = [row[c] if isinstance(row, dict) else row[idx] for idx, c in enumerate(cols)]
            w.writerow(["" if v is None else _EMPTY if v == "" else ("true" if v is True else "false" if v is False else v)
                        for v in vals])
        texts[t] = buf.getvalue()
    types = {t: dict(cols) for t, cols in schema.items()}
    try:
        query = prepare(sql, "auto", dialect, "duckdb", set(schema), schema, notes)
    except SqlError:
        return None
    con = _connect("duckdb")
    try:
        load_tables(con, "duckdb", texts, types)
        for t, cols in schema.items():
            for c, k in cols.items():
                if k in ("text", "str", "string"):
                    con.execute(f'UPDATE "{t}" SET "{c}" = \'\' WHERE "{c}" = \'{_EMPTY}\'')
        # _connect turns external access off, so profiling_output to a file is refused (found on DuckDB 1.5.6);
        # read the profile back from the connection instead.
        con.execute("PRAGMA enable_profiling = 'no_output'")
        con.execute(query).fetchall()
        return json.loads(con.get_profiling_information(format="json"))
    except Exception:
        return None
    finally:
        con.close()


def _extract_metrics(ops: list[dict], schema: dict[str, dict[str, str]]) -> dict | None:
    """Extract measured operator metrics from DuckDB profiling nodes; returns None if required keys are missing."""
    if not ops:
        return None
    valid_ops = 0
    cross_rows = 0
    fan_max = 0.0
    fan_inner_min = 0.0
    fan_left = 0.0
    scans: dict[str, list[dict]] = {t: [] for t in schema}
    low_tables = {t.lower(): t for t in schema}
    date_cols_by_table = {
        t: [c for c, k in cols.items() if k in ("date", "timestamp")]
        for t, cols in schema.items()
    }

    for op in ops:
        op_t = _op_type(op)
        rows = _op_rows(op)
        if not op_t or rows is None:
            continue
        valid_ops += 1
        extra = op.get("extra_info") if isinstance(op.get("extra_info"), dict) else {}
        children = [c for c in (op.get("children") or []) if isinstance(c, dict)]
        child_rows = [_op_rows(c) for c in children]
        have_child_rows = len(child_rows) >= 2 and all(r is not None for r in child_rows)

        is_conditionless_nl = op_t in _NL_JOIN_TYPES and not extra.get("Conditions")
        if (op_t == "CROSS_PRODUCT" or is_conditionless_nl) and have_child_rows:
            # Exclude 1-row scalar cross joins where at least one input has <= 1 row.
            if min(child_rows) >= 2 and rows > max(child_rows):
                cross_rows = max(cross_rows, rows)
        elif op_t in _JOIN_TYPES and have_child_rows:
            max_in = max(child_rows)
            min_in = min(child_rows)
            if max_in > 0:
                fan_max = max(fan_max, rows / max_in)
            join_type = str(extra.get("Join Type", "")).strip().upper()
            if join_type == "INNER" and min_in >= 2:
                fan_inner_min = max(fan_inner_min, rows / min_in)
            elif join_type in ("LEFT", "RIGHT"):
                preserved_in = child_rows[0] if join_type == "LEFT" else child_rows[1]
                if preserved_in > 0 and rows > preserved_in:
                    fan_left = max(fan_left, rows / preserved_in)
        elif op_t in _SCAN_TYPES:
            raw_tbl = extra.get("Table")
            if isinstance(raw_tbl, str) and raw_tbl.strip():
                bare = raw_tbl.strip().split(".")[-1].lower()
                tbl = low_tables.get(bare)
                if tbl is not None:
                    raw_filters = extra.get("Filters")
                    if isinstance(raw_filters, list):
                        ftext = " ".join(str(x) for x in raw_filters)
                    elif raw_filters is not None:
                        ftext = str(raw_filters)
                    else:
                        ftext = ""
                    dcols = date_cols_by_table.get(tbl, [])
                    has_date_filter = any(re.search(rf"\b{re.escape(c)}\b", ftext, re.I) for c in dcols)
                    scans[tbl].append({"rows": rows, "has_date_filter": has_date_filter})

    if valid_ops == 0:
        return None
    return {
        "cross_rows": cross_rows,
        "fan_max": fan_max,
        "fan_inner_min": fan_inner_min,
        "fan_left": fan_left,
        "scans": scans,
    }


def _select_inputs(inputs: list) -> list:
    non_empty = [inp for inp in inputs if any(inp.tables.get(t) for t in inp.tables)]
    if len(non_empty) <= 80:
        return non_empty
    return non_empty[:65] + non_empty[-15:]


def finops_warnings(
    old_sql: str,
    new_sql: str,
    schema: dict[str, dict[str, str]],
    old_dialect: str | None = None,
    new_dialect: str | None = None,
    inputs: list | None = None,
    notes: list[str] | None = None,
) -> list[dict]:
    """Return advisory FinOps warnings from DuckDB execution profiling on `inputs`.

    Each warning is a dict with keys: `code`, `message`, `old_measure`, `new_measure`, `input_label`.
    Returns [] (and appends a note when `notes` is given) if profiling cannot be obtained.
    """
    from fixwitness import sqlequiv

    old_q = sqlequiv.sanitize_refs(old_sql, schema, old_dialect)
    new_q = sqlequiv.sanitize_refs(new_sql, schema, new_dialect)
    if not inputs:
        keys = sqlequiv.join_key_classes(schema, old_q, new_q, dialect=old_dialect or new_dialect)
        inputs = sqlequiv.generate_inputs(
            schema,
            1337,
            60,
            sqlequiv.harvest_dates(old_q, new_q),
            sqlequiv.harvest_strings(old_q, new_q, dialect=old_dialect or new_dialect),
            keys,
            None,
            sqlequiv.harvest_bounds(old_q, new_q, dialect=old_dialect or new_dialect),
        )
    selected = _select_inputs(inputs)
    if not selected:
        return []

    profiled_pairs = 0
    best: dict[str, dict] = {}

    for inp in selected:
        old_prof = _profile_query(old_q, old_dialect, schema, inp.tables)
        new_prof = _profile_query(new_q, new_dialect, schema, inp.tables)
        if old_prof is None or new_prof is None:
            continue
        om = _extract_metrics(_walk_ops(old_prof), schema)
        nm = _extract_metrics(_walk_ops(new_prof), schema)
        if om is None or nm is None:
            continue
        profiled_pairs += 1

        if nm["cross_rows"] > 0 and nm["cross_rows"] > om["cross_rows"]:
            prev = best.get("CROSS_PRODUCT")
            if prev is None or nm["cross_rows"] > prev["new_measure"]:
                best["CROSS_PRODUCT"] = {
                    "code": "CROSS_PRODUCT",
                    "message": (
                        f"new query introduces or expands a conditionless cross product "
                        f"({nm['cross_rows']} rows vs {om['cross_rows']} rows in old)"
                    ),
                    "old_measure": om["cross_rows"],
                    "new_measure": nm["cross_rows"],
                    "input_label": inp.label,
                }

        std_fan = nm["fan_max"] > 2.0 and om["fan_max"] <= 2.0 and nm["fan_max"] > om["fan_max"]
        inner_fan = om["fan_max"] == 0.0 and nm["fan_inner_min"] > 2.0
        n_left = nm.get("fan_left", 0.0)
        o_left = om.get("fan_left", 0.0)
        left_fan = (
            n_left > 1.0
            and (o_left <= 1.0 or (n_left > 2.0 and o_left <= 2.0))
            and n_left > o_left
        )
        if std_fan or inner_fan or left_fan:
            if std_fan:
                new_ratio = round(nm["fan_max"], 2)
                old_ratio = round(om["fan_max"], 2)
            elif inner_fan:
                new_ratio = round(nm["fan_inner_min"], 2)
                old_ratio = round(om["fan_inner_min"], 2)
            else:
                new_ratio = round(n_left, 2)
                old_ratio = round(o_left, 2)
            prev = best.get("FAN_OUT")
            if prev is None or new_ratio > prev["new_measure"]:
                best["FAN_OUT"] = {
                    "code": "FAN_OUT",
                    "message": f"new query introduces join row amplification ({new_ratio}x vs {old_ratio}x in old)",
                    "old_measure": old_ratio,
                    "new_measure": new_ratio,
                    "input_label": inp.label,
                }

        for tbl, total_rows in ((t, len(inp.tables.get(t, []))) for t in schema):
            if total_rows <= 0:
                continue
            o_scans = om["scans"].get(tbl, [])
            n_scans = nm["scans"].get(tbl, [])
            if not o_scans or not n_scans or not any(s["has_date_filter"] for s in o_scans):
                continue
            o_rows = max(s["rows"] for s in o_scans)
            n_rows = max(s["rows"] for s in n_scans)
            if o_rows < total_rows and n_rows > o_rows:
                prev = best.get("DROPPED_PARTITION_FILTER")
                if prev is None or (n_rows - o_rows) > (prev["new_measure"] - prev["old_measure"]):
                    best["DROPPED_PARTITION_FILTER"] = {
                        "code": "DROPPED_PARTITION_FILTER",
                        "message": (
                            f"proxy warning (wider table scan, not a confirmed partition fact): "
                            f"scan of '{tbl}' emitted {n_rows} rows vs {o_rows} rows in old"
                        ),
                        "old_measure": o_rows,
                        "new_measure": n_rows,
                        "input_label": inp.label,
                    }

    if profiled_pairs == 0:
        if notes is not None:
            msg = "finops profiling unavailable: could not obtain DuckDB operator row counts"
            if msg not in notes:
                notes.append(msg)
        return []

    order = ("CROSS_PRODUCT", "FAN_OUT", "DROPPED_PARTITION_FILTER")
    return [best[k] for k in order if k in best]
