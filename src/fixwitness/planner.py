"""Input planner: rows that are legal by construction under the schema's declared constraints.

Off by default (check_equivalence(..., planner=True), CLI --planner). With the flag off nothing here runs.
A ColumnSpec says what one column may hold (kind, NULL allowed, unique groups, primary / foreign key, CHECK bounds, integer
width). legal_base() builds the ordinary first rows from those specs instead of drawing freely and repairing afterwards,
and clamp_pool() keeps a value pool inside what the column may hold. Tables with no declared constraint get exactly the
rows sqlequiv._typical gives (same random draws), so an unconstrained schema is unchanged even with the flag on.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta


@dataclass
class ColumnSpec:
    name: str
    kind: str
    nullable: bool = True
    unique_groups: list = field(default_factory=list)   # tuples of column names this column is part of
    pk: bool = False
    fk: tuple | None = None                             # (parent_table, parent_column)
    min: float | int | None = None
    max: float | int | None = None
    int_bits: int | None = None                         # 16, 32 or 64
    accepted: list | None = None


def specs_from(schema: dict[str, dict[str, str]], constraints: dict[str, dict] | None) -> dict[str, dict[str, ColumnSpec]]:
    """{table: {column: ColumnSpec}} from the tool's schema and a constraints dict (fixwitness.constraints)."""
    out: dict[str, dict[str, ColumnSpec]] = {}
    for t, cols in schema.items():
        info = (constraints or {}).get(t) or {}
        pk = info.get("primary_key") or []
        specs = {}
        for c, k in cols.items():
            specs[c] = ColumnSpec(
                name=c, kind=k, nullable=c not in info.get("not_null", []) and c not in pk,
                unique_groups=[tuple(u) for u in info.get("unique", []) if c in u], pk=c in pk,
                fk=tuple(info["foreign_keys"][c]) if c in info.get("foreign_keys", {}) else None,
                min=info.get("min", {}).get(c), max=info.get("max", {}).get(c),
                int_bits=info.get("int_bits", {}).get(c), accepted=(info.get("accepted") or {}).get(c))
        out[t] = specs
    return out


def constrained(spec: ColumnSpec) -> bool:
    return (not spec.nullable or bool(spec.unique_groups) or spec.fk is not None or spec.min is not None
            or spec.max is not None or spec.int_bits is not None or spec.accepted is not None)


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def allowed(spec: ColumnSpec, v) -> bool:
    """True when one value fits the column on its own (NULL rule, bounds, width, accepted list; not keys)."""
    if v is None:
        return spec.nullable
    n = _num(v)
    if n is not None and isinstance(n, float) and (math.isnan(n) or math.isinf(n)):
        return spec.kind == "number" and spec.min is None and spec.max is None
    if n is not None:
        if spec.min is not None and n < spec.min:
            return False
        if spec.max is not None and n > spec.max:
            return False
        if spec.int_bits and isinstance(n, int) and not -2 ** (spec.int_bits - 1) <= n < 2 ** (spec.int_bits - 1):
            return False
    if spec.accepted is not None and v not in spec.accepted:
        return False
    return True


def clamp_pool(spec: ColumnSpec, pool: list) -> list:
    """The pool without the values the column may not hold (None kept only when nullable)."""
    return [v for v in pool if allowed(spec, v)]


def fresh_value(spec: ColumnSpec, n: int):
    """The n-th value of a counter of this column's kind, inside its bounds (used for keys and empty pools)."""
    if spec.accepted:
        return spec.accepted[n % len(spec.accepted)]
    if spec.kind in ("integer", "number"):
        lo = spec.min if spec.min is not None else 1
        if isinstance(lo, float) and spec.kind == "integer":
            lo = math.ceil(lo)
        v = lo + n
        if spec.max is not None and v > spec.max:
            v = spec.max - n if spec.min is None or spec.max - n >= spec.min else spec.max
        return float(v) if spec.kind == "number" else int(v)
    if spec.kind == "text":
        return f"k{n}"
    if spec.kind == "date":
        return (date(2024, 1, 1) + timedelta(days=n)).isoformat()
    if spec.kind == "timestamp":
        return (datetime(2024, 1, 1) + timedelta(days=n)).isoformat(sep=" ")
    if spec.kind == "boolean":
        return n % 2 == 0
    return None


def _cell(v):
    if isinstance(v, float):
        return "nan" if math.isnan(v) else (0.0 if v == 0 else v)
    return repr(v) if isinstance(v, (dict, list)) else v


def _order(tables, specs) -> list[str]:
    """Parents before children (foreign keys); a cycle is broken in schema order."""
    done: list[str] = []
    todo = list(tables)
    while todo:
        ready = [t for t in todo if all(sp.fk is None or sp.fk[0] in done or sp.fk[0] == t or sp.fk[0] not in tables
                                        for sp in (specs.get(t) or {}).values())]
        nxt = ready[0] if ready else todo[0]
        done.append(nxt)
        todo.remove(nxt)
    return done


def legalize(tables: dict[str, list[dict]], specs: dict[str, dict[str, ColumnSpec]]) -> dict[str, list[dict]]:
    """The same rows with every declared rule made true: values out of bounds replaced, foreign keys pointed at existing
    parent keys, repeated keys given fresh values. Parents first, so a child points at the parent's final keys.
    Deterministic, no random draws."""
    out = {t: [dict(r) for r in rows] for t, rows in tables.items()}
    for t in _order(out, specs):
        rows = out[t]
        cs = specs.get(t) or {}
        for c, sp in cs.items():
            if not constrained(sp):
                continue
            n = 0
            for r in rows:
                if c in r and not allowed(sp, r[c]):
                    r[c] = fresh_value(sp, n)
                    n += 1
        parent_keys: dict[str, list] = {}
        for c, sp in cs.items():
            if sp.fk is None or sp.fk[0] not in out:
                continue
            keys = list(dict.fromkeys(r.get(sp.fk[1]) for r in out[sp.fk[0]] if r.get(sp.fk[1]) is not None))
            parent_keys[c] = keys
            have = {_cell(k) for k in keys}
            for i, r in enumerate(rows):
                if c in r and r[c] is not None and _cell(r[c]) not in have:
                    r[c] = keys[i % len(keys)] if keys else None
            if not keys and not sp.nullable:
                rows[:] = [r for r in rows if c not in r]   # no parent row to point at: a child row cannot exist
        for group in dict.fromkeys(g for sp in cs.values() for g in sp.unique_groups):
            free = [c for c in reversed(group) if c in cs and c not in parent_keys] or [c for c in reversed(group) if c in cs]
            if not free:
                continue
            col, sp = free[0], cs[free[0]]
            seen: set = set()
            n = 0
            for r in rows:
                key = tuple(_cell(r.get(c)) for c in group)
                tries = 0
                while not any(v is None for v in key) and key in seen and tries < 1000:
                    if col in parent_keys and parent_keys[col]:
                        r[col] = parent_keys[col][n % len(parent_keys[col])]
                    else:
                        r[col] = fresh_value(sp, n)
                    n += 1
                    tries += 1
                    key = tuple(_cell(r.get(c)) for c in group)
                seen.add(key)
    return out


def legal_base(specs: dict[str, dict[str, ColumnSpec]], rnd: random.Random, rows: int = 4) -> dict[str, list[dict]]:
    """The ordinary first rows: one draw per cell, in schema order, from the column's clamped pool (as _typical draws,
    so a table without constraints gets _typical's rows), then made legal with legalize()."""
    from fixwitness.sqlequiv import pool_of
    out = {}
    for t, cs in specs.items():
        out[t] = []
        for _ in range(rows):
            row = {}
            for c, sp in cs.items():
                pool = [v for v in pool_of(sp.kind) if v is not None]
                if constrained(sp):
                    pool = clamp_pool(sp, pool) or [fresh_value(sp, 0)]
                row[c] = rnd.choice(pool)
            out[t].append(row)
    return legalize(out, specs)


def column_pool(specs: dict[str, dict[str, ColumnSpec]] | None, t: str, c: str, pool: list) -> list:
    """`pool` for one column: clamped when a spec constrains it, else unchanged (the same list object)."""
    sp = (specs or {}).get(t, {}).get(c)
    if sp is None or not constrained(sp):
        return pool
    return clamp_pool(sp, pool) or [fresh_value(sp, 0)]


QUOTAS: dict[str, float] = {
    "base": 0.05,  # anchor empty, single-row, typical, and sample fixtures
    "null_dup": 0.10,  # catch NULL, duplicate-row, and all-equal edge cases
    "multiplicity": 0.08,  # expose join cardinality and repeated-key bugs
    "random": 0.15,  # keep broad fuzz coverage beyond targeted probes
    "boundary": 0.10,  # cover value and single-row literal boundaries
    "gap": 0.12,  # protect expr, cast, timestamp, round, and window gaps
    "fanout": 0.08,  # retain literal fan-out join expansion probes
    "agg_threshold": 0.08,  # guard aggregate threshold crossings
    "witness": 0.06,  # preserve targeted witness rows separating queries
    "plant": 0.06,  # preserve explicitly planted counterexamples
}


def mechanism_of(label: str) -> str:
    """Classify an input label into its generating mechanism."""
    if label.startswith("plant "):
        return "plant"
    if label.startswith("witness rows"):
        return "witness"
    if label.startswith("fan-out with literal"):
        return "fanout"
    if label.endswith("(agg boundary)"):
        return "agg_threshold"
    if (
        label.endswith(
            (
                "(expr threshold)",
                "(cast boundary)",
                "(product threshold)",
                "(timestamp boundary)",
            )
        )
        or ": window order disagreement" in label
        or ": round(" in label
    ):
        return "gap"
    if label.endswith("(boundary)"):
        return "boundary"
    if label.startswith("random #"):
        return "random"
    if label.startswith("join keys shared") or (
        ": key " in label and label.endswith(" repeated with other values")
    ):
        return "multiplicity"
    if (
        label in ("typical rows", "every table empty")
        or label.endswith(" empty")
        or label.endswith(": one row")
        or label.startswith("your sample rows")
    ):
        return "base"
    if " NULL" in label or "every row duplicated" in label or "all equal" in label:
        return "null_dup"
    if " in one row" in label:
        return "boundary"
    return "gap"


def tag_inputs(inputs: list) -> list:
    """Tag each input's mechanism field from its label in place."""
    for inp in inputs:
        inp.mechanism = mechanism_of(inp.label)
    return inputs


def budget_select(inputs: list, max_inputs: int) -> tuple[list, dict]:
    """Select up to max_inputs preserving order and per-mechanism quotas."""
    quotas = {m: int(q * max_inputs) for m, q in QUOTAS.items()}
    offered: dict[str, int] = {}
    by_mech: dict[str, list[int]] = {}
    for idx, inp in enumerate(inputs):
        mech = inp.mechanism
        offered[mech] = offered.get(mech, 0) + 1
        by_mech.setdefault(mech, []).append(idx)

    if len(inputs) <= max_inputs:
        report = {
            "quotas": quotas,
            "offered": offered,
            "kept": dict(offered),
            "dropped": {m: 0 for m in offered},
        }
        return list(inputs), report

    chosen: set[int] = set()
    for mech in QUOTAS:
        cap = quotas[mech]
        if cap <= 0:
            continue
        for idx in by_mech.get(mech, ())[:cap]:
            chosen.add(idx)

    remaining = max_inputs - len(chosen)
    if remaining > 0:
        for idx in range(len(inputs)):
            if idx not in chosen:
                chosen.add(idx)
                remaining -= 1
                if remaining == 0:
                    break

    selected = [inp for idx, inp in enumerate(inputs) if idx in chosen]
    kept = {m: 0 for m in offered}
    for inp in selected:
        kept[inp.mechanism] += 1
    dropped = {m: offered[m] - kept[m] for m in offered}
    report = {
        "quotas": quotas,
        "offered": offered,
        "kept": kept,
        "dropped": dropped,
    }
    return selected, report
