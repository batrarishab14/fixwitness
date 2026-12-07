"""Schema and config diff: what changed around the query, not in it.

Compares two dbt manifests (old and new, as dicts or manifest.json files) model by model and reports:
- output columns removed or added (names read from the compiled SQL, or the declared columns),
- materialization changed (table <-> view <-> incremental ...),
- target schema, database or alias changed (the relation name moves),
- incremental settings changed (strategy, unique_key, on_schema_change),
- an incremental model with on_schema_change=ignore whose columns changed (new columns never reach the
  existing table).

Needs no data and no warehouse. sqlglot is optional: without it only declared columns and config are compared.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

HIGH, MEDIUM, INFO = "high", "medium", "info"
_IGNORE = (None, "ignore")


@dataclass(frozen=True)
class Finding:
    model: str
    kind: str
    severity: str
    detail: str


def _load(m):
    return json.loads(Path(m).read_text(encoding="utf-8")) if isinstance(m, (str, Path)) else m


def _output_columns(node: dict) -> list[str] | None:
    """Output column names, lowercased; None when they cannot be known (select * and no declared columns)."""
    code = node.get("compiled_code") or node.get("compiled_sql")
    if code:
        try:
            import sqlglot
            from sqlglot import exp
            tree = sqlglot.parse_one(code)
            sel = tree if isinstance(tree, exp.Select) else tree.find(exp.Select) if tree is not None else None
            if isinstance(tree, (exp.Union, exp.Subquery)):
                sel = tree.this if isinstance(tree.this, exp.Select) else sel
            if sel is not None and not any(isinstance(e, exp.Star) or (isinstance(e, exp.Column) and isinstance(e.this, exp.Star))
                                           for e in sel.expressions):
                names = [n.lower() for n in sel.named_selects]
                if names and all(names):
                    return names
        except Exception:
            pass
    declared = node.get("columns") or {}
    return [c.lower() for c in declared] or None


def _models(manifest: dict) -> dict[str, dict]:
    return {n["name"]: n for n in (manifest.get("nodes") or {}).values() if n.get("resource_type") == "model"}


def _cfg(node: dict) -> dict:
    return node.get("config") or {}


def diff_manifests(old, new) -> list[Finding]:
    old, new = _models(_load(old)), _models(_load(new))
    out: list[Finding] = []
    for name in sorted(set(old) - set(new)):
        out.append(Finding(name, "model_removed", HIGH, "model no longer exists; anything reading it breaks"))
    for name in sorted(set(new) - set(old)):
        out.append(Finding(name, "model_added", INFO, "new model"))
    for name in sorted(set(old) & set(new)):
        o, n = old[name], new[name]
        co, cn = _cfg(o), _cfg(n)
        mo, mn = co.get("materialized"), cn.get("materialized")
        if mo != mn:
            out.append(Finding(name, "materialization_changed", HIGH,
                               f"materialized {mo} -> {mn}: the relation is replaced by a different kind of object"))
        for key, label in (("schema", "schema"), ("database", "database"), ("alias", "alias")):
            a, b = o.get(key) or co.get(key), n.get(key) or cn.get(key)
            if a != b:
                out.append(Finding(name, f"{label}_changed", HIGH, f"{label} {a} -> {b}: the model is built at a different name or location"))
        ro, rn = o.get("relation_name"), n.get("relation_name")
        if ro != rn and not any(f.model == name and f.kind in ("schema_changed", "database_changed", "alias_changed") for f in out):
            out.append(Finding(name, "relation_changed", HIGH, f"relation {ro} -> {rn}"))
        for key in ("incremental_strategy", "unique_key", "on_schema_change", "partition_by", "cluster_by"):
            a, b = co.get(key), cn.get(key)
            if a != b and (mn == "incremental" or mo == "incremental"):
                out.append(Finding(name, f"{key}_changed", MEDIUM, f"{key} {a!r} -> {b!r}"))
        cols_o, cols_n = _output_columns(o), _output_columns(n)
        if cols_o is not None and cols_n is not None:
            removed, added = [c for c in cols_o if c not in cols_n], [c for c in cols_n if c not in cols_o]
            for c in removed:
                out.append(Finding(name, "column_removed", HIGH, f"output column {c} removed"))
            for c in added:
                out.append(Finding(name, "column_added", MEDIUM, f"output column {c} added"))
            if (removed or added) and mn == "incremental" and cn.get("on_schema_change") in _IGNORE:
                out.append(Finding(name, "incremental_ignores_schema_change", HIGH,
                                   "incremental with on_schema_change=ignore: changed columns do not reach the existing table "
                                   "until a full refresh"))
        for c, d in (n.get("columns") or {}).items():
            t_old, t_new = ((o.get("columns") or {}).get(c) or {}).get("data_type"), (d or {}).get("data_type")
            if t_old and t_new and str(t_old).lower() != str(t_new).lower():
                out.append(Finding(name, "column_type_changed", HIGH, f"column {c} type {t_old} -> {t_new}"))
    return out


def verdict(findings: list[Finding]) -> str:
    """'different' when any high or medium finding exists, else 'equivalent'."""
    return "different" if any(f.severity in (HIGH, MEDIUM) for f in findings) else "equivalent"


def render(findings: list[Finding]) -> str:
    if verdict(findings) == "equivalent":
        return "fixwitness schema-diff: no schema or config change"
    return "\n".join(["fixwitness schema-diff: schema or config changed"] +
                     [f"  [{f.severity}] {f.model}: {f.kind} - {f.detail}" for f in findings])
