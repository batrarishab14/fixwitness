"""Changes that the compiled SQL of a dbt project does not show, so "nothing differs" proves nothing about them.

dbt-check and dbt-impact compare compiled models on generated inputs. Two kinds of edit never reach that comparison:

* an incremental model's `is_incremental()` branch and incremental settings: without the table in the warehouse
  `dbt compile` renders the full-refresh query only;
* seed data: the inputs are generated, so the rows in a seed file are never read.

Models touched by either, and everything that reads them, are UNVERIFIED instead of SAME. A DIFFERS stays.
"""
from __future__ import annotations

import functools
import json
import re
from pathlib import Path

_SETTINGS = ("incremental_strategy", "unique_key", "on_schema_change", "incremental_predicates", "full_refresh",
             "merge_update_columns", "merge_exclude_columns", "partition_by", "cluster_by", "event_time", "lookback",
             "batch_size", "begin")
_SEED_SETTINGS = ("column_types", "delimiter", "quote_columns")
# macros that come with dbt and its adapters: they differ between dbt versions, not because of the edit
_DBT_OWN = ("dbt", "dbt_bigquery", "dbt_databricks", "dbt_duckdb", "dbt_postgres", "dbt_redshift", "dbt_snowflake",
            "dbt_spark")
_TAG = re.compile(r"\{%[-+]?\s*(.*?)\s*[-+]?%\}", re.S)


def _norm(code: str) -> str:
    """Source without SQL and Jinja comments, whitespace collapsed outside quotes."""
    out: list[str] = []
    i, n, quote, gap = 0, len(code), "", False
    while i < n:
        c = code[i]
        if quote:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(code[i + 1])
                i += 1
            elif c == quote:
                quote = ""
            i += 1
            continue
        end = None
        for start, stop in (("{#", "#}"), ("/*", "*/"), ("--", "\n")):
            if code.startswith(start, i):
                j = code.find(stop, i + 2)
                end = n if j < 0 else j + len(stop)
                break
        if end is not None:
            i, gap = end, True
            continue
        if c.isspace():
            gap = True
        else:
            if gap and out:
                out.append(" ")
            gap = False
            out.append(c)
            if c in "'\"":
                quote = c
        i += 1
    return "".join(out)


def _incremental_blocks(code: str) -> list[str]:
    """Each `{% if ... is_incremental() ... %} ... {% endif %}` block of a source file, comments dropped."""
    code = _norm(code)
    blocks: list[str] = []
    stack: list[list] = []   # [start offset, mentions is_incremental]
    for m in _TAG.finditer(code):
        words = m.group(1).split(None, 1)
        head = words[0] if words else ""
        if head == "if":
            stack.append([m.start(), "is_incremental" in m.group(1)])
        elif head == "elif" and stack:
            stack[-1][1] = stack[-1][1] or "is_incremental" in m.group(1)
        elif head == "endif" and stack:
            start, incremental = stack.pop()
            if incremental:
                blocks.append(code[start:m.end()])
    return blocks


def _load(manifest) -> dict:
    if isinstance(manifest, dict):
        return manifest
    return json.loads(Path(manifest).read_text(encoding="utf-8"))


def _by_name(raw: dict, kind: str) -> dict[str, tuple[str, dict]]:
    return {n["name"]: (uid, n) for uid, n in (raw.get("nodes") or {}).items()
            if n.get("resource_type") == kind and n.get("name")}


def _macros(raw: dict, node: dict) -> dict[str, str]:
    """Project and package macros the node calls, directly or through another macro."""
    all_macros = raw.get("macros") or {}
    out: dict[str, str] = {}
    todo = list((node.get("depends_on") or {}).get("macros") or [])
    while todo:
        uid = todo.pop()
        m = all_macros.get(uid)
        if uid in out or m is None or (m.get("package_name") or "") in _DBT_OWN:
            continue
        out[uid] = _norm(str(m.get("macro_sql") or ""))
        todo += list((m.get("depends_on") or {}).get("macros") or [])
    return out


def _compiled(node: dict):
    code = node.get("compiled_code", node.get("compiled_sql"))
    return None if code is None else _norm(str(code))


def _source(node: dict) -> str:
    return str(node.get("raw_code", node.get("raw_sql")) or "")


def _incremental_reason(raw0: dict, raw1: dict, old: dict, new: dict) -> str | None:
    c0, c1 = old.get("config") or {}, new.get("config") or {}
    m0, m1 = c0.get("materialized"), c1.get("materialized")
    if "incremental" not in (m0, m1):
        return None
    if m0 != m1:
        return (f"materialized {m0} -> {m1}: only the full-refresh query is compared, not what an incremental "
                "run does to the existing table")
    changed = [k for k in _SETTINGS if c0.get(k) != c1.get(k)]
    if changed:
        return "incremental settings changed (" + ", ".join(changed) + "): an incremental run is not compared"
    if _incremental_blocks(_source(old)) != _incremental_blocks(_source(new)):
        return "the is_incremental() branch changed: only the full-refresh query is compared, not that branch"
    if _compiled(old) == _compiled(new):
        if _norm(_source(old)) != _norm(_source(new)):
            return ("the model's source changed but its compiled SQL did not (compiled as a full refresh): what an "
                    "incremental run does was not compared")
        if _macros(raw0, old) != _macros(raw1, new):
            return ("a macro this incremental model calls changed but its compiled SQL did not: what an incremental "
                    "run does was not compared")
    return None


def _changed_seeds(raw0: dict, raw1: dict) -> tuple[dict[str, str], list[str]]:
    """({unique_id: name} of seeds whose data or load settings changed, names too large for dbt to checksum)."""
    old, new = _by_name(raw0, "seed"), _by_name(raw1, "seed")
    changed: dict[str, str] = {}
    unknown: list[str] = []
    for name in sorted(set(old) & set(new)):
        (_, a), (uid, b) = old[name], new[name]
        ca, cb = a.get("checksum") or {}, b.get("checksum") or {}
        ka, kb = a.get("config") or {}, b.get("config") or {}
        if ca != cb or any(ka.get(k) != kb.get(k) for k in _SEED_SETTINGS):
            changed[uid] = name
        elif ca.get("name") == "path":
            unknown.append(name)
    return changed, unknown


def _table(node: dict) -> str:
    return str(node.get("relation_name") or "").replace('"', "").replace("`", "").lower()


def add_uncompiled(result: dict, raw0: dict, raw1: dict) -> dict:
    """`result` of dbt-impact with the models that the compiled SQL cannot vouch for marked UNVERIFIED."""
    old, new = _by_name(raw0, "model"), _by_name(raw1, "model")
    reasons: dict[str, str] = {}     # unique_id -> why
    edited: set[str] = set()
    for name in sorted(set(old) & set(new)):
        why = _incremental_reason(raw0, raw1, old[name][1], new[name][1])
        if why:
            reasons[new[name][0]] = why
            edited.add(new[name][0])
    seeds, too_large = _changed_seeds(raw0, raw1)
    not_checked = list(result.get("not_checked") or [])
    if seeds:
        not_checked.append("changed seed data (inputs are generated, seed rows are not compared): "
                           + ", ".join(sorted(seeds.values())))
    if too_large:
        not_checked.append("seeds too large for dbt to checksum, so an edit to them is not noticed: "
                           + ", ".join(too_large))
    nodes = raw1.get("nodes") or {}
    readers: dict[str, list[str]] = {}
    for uid, node in nodes.items():
        if node.get("resource_type") == "model":
            for dep in (node.get("depends_on") or {}).get("nodes") or []:
                readers.setdefault(dep, []).append(uid)
    start = [(uid, f"it reads {name}, which has this: {why}") for uid, why in reasons.items()
             for name in [nodes[uid]["name"]]]
    for uid, name in seeds.items():
        # a model may read the seed's table through ref() or through a source() that names the same table
        table = _table(nodes[uid])
        same_table = [sid for sid, s in (raw1.get("sources") or {}).items() if table and _table(s) == table]
        start += [(t, f"seed {name} changed and seed data is not compared") for t in (uid, *same_table)]
    todo = [(r, why) for uid, why in start for r in readers.get(uid, ())]
    while todo:
        uid, why = todo.pop(0)
        if uid not in reasons:
            reasons[uid] = why
            todo += [(r, why) for r in readers.get(uid, ())]
    out = dict(result, not_checked=not_checked)
    if not reasons:
        return out
    models = [dict(r) for r in result.get("models") or []]
    rows = {r.get("model"): r for r in models}
    for uid, why in sorted(reasons.items()):
        node = nodes.get(uid)
        if node is None or node.get("resource_type") != "model":
            continue
        if (node.get("config") or {}).get("materialized") == "ephemeral":
            continue
        row = rows.get(node["name"])
        if row is None:
            models.append({"model": node["name"], "path": node.get("original_file_path") or "",
                           "role": "edited" if uid in edited else "downstream", "status": "UNVERIFIED",
                           "reason_code": "UNSURE", "reason": why})
        elif row.get("status") == "SAME":
            row.update(status="UNVERIFIED", reason_code="UNSURE", reason=why)
            for k in ("proved", "evidence"):
                row.pop(k, None)
    statuses = {r.get("status") for r in models}
    if models:
        out["status"] = ("DIFFERS" if "DIFFERS" in statuses or result.get("status") == "DIFFERS"
                         else "UNVERIFIED" if "UNVERIFIED" in statuses or result.get("status") == "UNVERIFIED" else "SAME")
        out.pop("reason", None)
        out.pop("reason_code", None)
    out["models"] = models
    return out


def flag_uncompiled_changes(dbt_impact):
    """Wrap dbt_impact so every way it returns also accounts for what compiled SQL cannot show."""
    @functools.wraps(dbt_impact)
    def wrapper(old_manifest, new_manifest, *args, **kwargs):
        result = dbt_impact(old_manifest, new_manifest, *args, **kwargs)
        try:
            raw0, raw1 = _load(old_manifest), _load(new_manifest)
        except (OSError, ValueError):
            return result   # dbt_impact has already answered that the manifest cannot be read
        return add_uncompiled(result, raw0, raw1)
    return wrapper
