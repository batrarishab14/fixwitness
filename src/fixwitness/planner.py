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


# ---------------------------------------------------------------- PLANT: targets and skeleton rows
import copy  # noqa: E402


class _FrozenDict(dict):
    """Read-only, hashable dict subclass for Target.agg."""

    def __hash__(self) -> int:
        return hash(tuple(sorted(self.items())))

    def _readonly(self, *args, **kwargs):
        raise TypeError("_FrozenDict is immutable")

    __setitem__ = _readonly
    __delitem__ = _readonly
    clear = _readonly
    pop = _readonly
    popitem = _readonly
    setdefault = _readonly
    update = _readonly
    __ior__ = _readonly


@dataclass(frozen=True)
class Target:
    """One value to plant on a table column (or aggregate threshold)."""
    table: str
    column: str
    value: object
    source: str
    agg: _FrozenDict | None = None
    values: tuple | None = None
    context: tuple | None = None   # ((column, value), ...) set on the same planted rows (PDIFF co-satisfaction)

    def __post_init__(self) -> None:
        if self.agg is not None and not isinstance(self.agg, _FrozenDict):
            object.__setattr__(self, "agg", _FrozenDict(dict(self.agg)))

    @property
    def agg_dict(self) -> dict | None:
        if self.agg is None:
            return None
        return dict(self.agg)


_AGG_OP_SYMBOLS = {"GT": ">", "GTE": ">=", "LT": "<", "LTE": "<=", "EQ": "=", "NEQ": "<>"}

_INT_TYPES = frozenset({
    "int", "integer", "bigint", "smallint", "tinyint", "mediumint",
    "int1", "int2", "int4", "int8", "uint8", "uint16", "uint32", "uint64",
    "long", "short", "hugeint",
})
_FLOAT_TYPES = frozenset({
    "float", "float4", "float8", "double", "double precision",
    "real", "numeric", "decimal", "number", "dec", "fixed",
})
_TEXT_TYPES = frozenset({
    "text", "varchar", "char", "character", "character varying",
    "string", "str", "clob", "nvarchar", "nchar", "bpchar", "ntext",
    "tinytext", "mediumtext", "longtext",
})


def targets_from_harvest(bounds, agg_thresholds) -> list[Target]:
    """Convert harvested bounds and aggregate thresholds into deduplicated Targets."""
    out: list[Target] = []
    seen: set[Target] = set()
    for col, val in bounds or ():
        if col is None:
            continue
        t = Target(table="", column=col, value=val, source="bounds")
        if t not in seen:
            seen.add(t)
            out.append(t)
    for fn, col, op_name, threshold in agg_thresholds or ():
        symbol = _AGG_OP_SYMBOLS.get(str(op_name).upper(), op_name)
        fn_name = fn.lower() if isinstance(fn, str) else fn
        t = Target(
            table="",
            column=col or "*",
            value=threshold,
            source="agg_threshold",
            agg={"fn": fn_name, "op": symbol, "threshold": threshold},
        )
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


def _simple_value(col: str, dtype: str, i: int, fallback: object) -> object:
    base_t = str(dtype or "").split("(")[0].strip().lower()
    if base_t in _INT_TYPES:
        return i + 1
    if base_t in _FLOAT_TYPES:
        return float(i + 1)
    if base_t in _TEXT_TYPES:
        return f"{col}{i}"
    return fallback


def _first_required(tbl: str, col: str, old_side, new_side) -> tuple[bool, object]:
    if old_side is not None:
        vals = old_side.required.get((tbl, col))
        if vals:
            return True, vals[0]
    if new_side is not None:
        vals = new_side.required.get((tbl, col))
        if vals:
            return True, vals[0]
    return False, None


def _apply_overrides(rows: list[dict], overrides: dict | None) -> None:
    if not overrides:
        return
    for col, vals in overrides.items():
        for i, val in enumerate(vals):
            if i < len(rows):
                rows[i][col] = val


def skeleton_rows(
    schema,
    specs,
    classes,
    old_sql,
    new_sql,
    dialect,
    base,
    table,
    n,
    overrides=None,
) -> dict[str, list[dict]]:
    """Build n skeleton rows for table plus one matching row per joined table."""
    from fixwitness.witness import _read_side, _satisfying  # noqa: F401
    old_side = _read_side(old_sql, schema, dialect) if old_sql else None
    new_side = _read_side(new_sql, schema, dialect) if new_sql else None
    if old_side is None and new_side is None:
        return {}
    tables: dict[str, list[dict]] = copy.deepcopy(
        {t: list(rows) for t, rows in (base or {}).items()}
    )
    cols = schema.get(table, {})
    base_rows = tables.get(table) or []
    base_row = base_rows[0] if base_rows else {}
    col_names = list(cols.keys()) if cols else list(base_row.keys())
    key_cols: set[str] = set()
    if old_side is not None:
        key_cols.update(old_side.keys.get(table, ()))
    if new_side is not None:
        key_cols.update(new_side.keys.get(table, ()))
    class_shared: dict[str, object] = {}
    joined_assignments: dict[str, dict[str, object]] = {}
    for cls in classes or ():
        cls_sorted = sorted(cls)
        table_cols = [c for t, c in cls_sorted if t == table]
        if not table_cols:
            continue
        shared_found = False
        shared_val: object = None
        for c in table_cols:
            has_req, req_val = _first_required(table, c, old_side, new_side)
            if has_req:
                shared_val = req_val
                shared_found = True
                break
        if not shared_found:
            for t, c in cls_sorted:
                if t != table:
                    has_req, req_val = _first_required(t, c, old_side, new_side)
                    if has_req:
                        shared_val = req_val
                        shared_found = True
                        break
        if not shared_found:
            for c in table_cols:
                if c in base_row:
                    shared_val = base_row[c]
                    shared_found = True
                    break
        if not shared_found:
            first_c = table_cols[0]
            shared_val = _simple_value(first_c, cols.get(first_c, ""), 0, None)
        for c in table_cols:
            key_cols.add(c)
            if c not in class_shared:
                class_shared[c] = shared_val
        for t, c in cls_sorted:
            if t != table:
                joined_assignments.setdefault(t, {}).setdefault(c, shared_val)
    rows: list[dict] = []
    for i in range(n):
        row: dict = {}
        for col in col_names:
            has_req, req_val = _first_required(table, col, old_side, new_side)
            if has_req:
                row[col] = copy.deepcopy(req_val)
            elif col in class_shared:
                row[col] = copy.deepcopy(class_shared[col])
            elif col in key_cols:
                if col in base_row:
                    row[col] = copy.deepcopy(base_row[col])
                else:
                    row[col] = _simple_value(col, cols.get(col, ""), 0, None)
            else:
                row[col] = _simple_value(
                    col, cols.get(col, ""), i, copy.deepcopy(base_row.get(col))
                )
        rows.append(row)
    tables[table] = rows
    for other_table, col_map in joined_assignments.items():
        other_cols = schema.get(other_table, {})
        other_base_rows = tables.get(other_table) or []
        other_base_row = other_base_rows[0] if other_base_rows else {}
        jrow = copy.deepcopy(other_base_row)
        other_col_names = (
            list(other_cols.keys()) if other_cols else list(other_base_row.keys())
        )
        for col in other_col_names:
            has_req, req_val = _first_required(other_table, col, old_side, new_side)
            if has_req:
                jrow[col] = copy.deepcopy(req_val)
            elif col not in jrow:
                jrow[col] = _simple_value(col, other_cols.get(col, ""), 0, None)
        for col, val in col_map.items():
            jrow[col] = copy.deepcopy(val)
        tables[other_table] = [jrow]
    _apply_overrides(tables[table], overrides)
    if specs:
        res = legalize(tables, specs)
        if isinstance(res, dict):
            tables = res
        if table in tables:
            _apply_overrides(tables[table], overrides)
    return tables



def _fits_kind(kind, value) -> bool:
    """True when a planted value can be stored in a column of this schema kind (a bound harvested from a comparison
    such as `row_number() ... = 1` must not be planted into a timestamp column)."""
    import datetime as _dt
    import re as _re
    k = str(kind or "").lower()
    if value is None:
        return True
    if k == "integer":
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        # a literal such as 9223372036854775808 (a hash threshold) cannot be stored in a 64-bit integer column
        return isinstance(value, int) and not isinstance(value, bool) and -(2 ** 63) <= value < 2 ** 63
    if k == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if k == "boolean":
        return isinstance(value, bool)
    if k == "text":
        return isinstance(value, str)
    if k == "date":
        return isinstance(value, _dt.date) or (isinstance(value, str) and bool(_re.match(r"^\d{4}-\d{2}-\d{2}$", value)))
    if k == "timestamp":
        return isinstance(value, _dt.date) or (
            isinstance(value, str) and bool(_re.match(r"^\d{4}-\d{2}-\d{2}([ T]\d{2}:\d{2}:\d{2}(\.\d+)?)?$", value)))
    return True


def plant(schema, specs, pools, classes, old_sql, new_sql, dialect, base, targets, max_inputs=60, report=None) -> list[tuple[str, dict]]:
    """Build targeted inputs that plant literal bounds and aggregate groups."""
    try:
        import json
        import sqlglot
        from sqlglot import exp
        if not isinstance(old_sql, str) or not isinstance(new_sql, str) or not old_sql.strip() or not new_sql.strip():
            return []
        if not isinstance(schema, dict):
            return []
        try:
            old_tree = sqlglot.parse_one(old_sql, read=dialect or None)
            new_tree = sqlglot.parse_one(new_sql, read=dialect or None)
        except Exception:
            return []
        if old_tree is None or new_tree is None:
            return []
        int_types = {
            "int", "integer", "bigint", "smallint", "tinyint",
            "int2", "int4", "int8", "mediumint", "serial", "bigserial",
        }
        flip_op = {
            "EQ": "EQ", "NEQ": "NEQ",
            "GT": "LT", "GTE": "LTE",
            "LT": "GT", "LTE": "GTE",
        }
        op_types = [
            (exp.EQ, "EQ"), (exp.NEQ, "NEQ"),
            (exp.GT, "GT"), (exp.GTE, "GTE"),
            (exp.LT, "LT"), (exp.LTE, "LTE"),
        ]

        def _is_int_col(col_type):
            base_t = str(col_type or "").lower().split("(")[0].strip()
            return base_t in int_types

        def _is_num(v):
            return isinstance(v, (int, float)) and not isinstance(v, bool)

        def _val_key(v):
            try:
                hash(v)
                return (isinstance(v, bool), v)
            except TypeError:
                return (False, repr(v))

        def _resolve_col(cols, col):
            if col in cols:
                return col
            low = col.lower()
            for c in cols:
                if c.lower() == low:
                    return c
            return None

        def _default_for_type(col_type):
            base_t = str(col_type or "").lower().split("(")[0].strip()
            if base_t in int_types:
                return 1
            if base_t in {"float", "double", "real", "decimal", "numeric", "number"}:
                return 1.0
            if base_t in {"bool", "boolean"}:
                return True
            if base_t == "date":
                return date(2020, 1, 1)
            if "timestamp" in base_t or "datetime" in base_t:
                return datetime(2020, 1, 1, 0, 0, 0)
            return "a"

        def _num_lit(node):
            while isinstance(node, exp.Paren):
                node = node.this
            if isinstance(node, exp.Neg):
                inner = _num_lit(node.this)
                return None if inner is None else -inner
            if isinstance(node, exp.Literal) and node.is_number:
                raw = node.this
                try:
                    if any(ch in raw for ch in (".", "e", "E")):
                        return float(raw)
                    return int(raw)
                except Exception:
                    return None
            return None

        def _unwrap_col(node):
            while isinstance(node, exp.Paren):
                node = node.this
            return node if isinstance(node, exp.Column) else None

        def _flatten_and(expr, out_list):
            while isinstance(expr, exp.Paren):
                expr = expr.this
            if isinstance(expr, exp.And):
                _flatten_and(expr.left, out_list)
                _flatten_and(expr.right, out_list)
            else:
                out_list.append(expr)

        def _alias_map(sel):
            amap = {}
            tables_seen = []
            frm = sel.args.get("from_") or sel.args.get("from")
            if frm is not None and isinstance(frm.this, exp.Table):
                tname = frm.this.name.lower()
                alias = frm.this.alias_or_name.lower()
                if tname:
                    amap[alias] = tname
                    amap[tname] = tname
                    tables_seen.append(tname)
            for j in sel.args.get("joins") or ():
                if isinstance(j.this, exp.Table):
                    tname = j.this.name.lower()
                    alias = j.this.alias_or_name.lower()
                    if tname:
                        amap[alias] = tname
                        amap[tname] = tname
                        tables_seen.append(tname)
                else:
                    tables_seen.append("")
            single = tables_seen[0] if len(tables_seen) == 1 and tables_seen[0] else ""
            return amap, single

        def _select_col_preds(sel, tbl, col):
            whr = sel.args.get("where")
            if whr is None or whr.this is None:
                return {}
            amap, single = _alias_map(sel)
            conjuncts = []
            _flatten_and(whr.this, conjuncts)
            col_low = col.lower()
            tbl_low = tbl.lower()
            groups = {}
            for node in conjuncts:
                while isinstance(node, exp.Paren):
                    node = node.this
                op_name = None
                for cls, name in op_types:
                    if isinstance(node, cls):
                        op_name = name
                        break
                if op_name is None:
                    continue
                lhs, rhs = node.left, node.right
                cnode = _unwrap_col(lhs)
                nval = _num_lit(rhs)
                if cnode is None or nval is None:
                    cnode = _unwrap_col(rhs)
                    nval = _num_lit(lhs)
                    if cnode is None or nval is None:
                        continue
                    op_name = flip_op[op_name]
                if cnode.name.lower() != col_low:
                    continue
                if cnode.table:
                    qual = amap.get(cnode.table.lower(), cnode.table.lower())
                else:
                    qual = single
                if qual and qual != tbl_low:
                    continue
                groups.setdefault(qual, []).append((op_name, nval))
            return groups

        def _eval_pred(val, op_name, num):
            if op_name == "EQ":
                return val == num
            if op_name == "NEQ":
                return val != num
            if op_name == "GT":
                return val > num
            if op_name == "GTE":
                return val >= num
            if op_name == "LT":
                return val < num
            if op_name == "LTE":
                return val <= num
            return True

        def _holds_for_value(preds, val):
            if not _is_num(val):
                return False
            try:
                return all(_eval_pred(val, op_name, num) for op_name, num in preds)
            except Exception:
                return False

        def _holds_for_any(preds, is_int):
            if not preds:
                return True
            eq_vals = [num for op_name, num in preds if op_name == "EQ"]
            if eq_vals:
                return _holds_for_value(preds, eq_vals[0])
            neq_vals = {num for op_name, num in preds if op_name == "NEQ"}
            lo, lo_inc = None, False
            hi, hi_inc = None, False
            for op_name, num in preds:
                if op_name == "GT":
                    if lo is None or num > lo or (num == lo and lo_inc):
                        lo, lo_inc = num, False
                elif op_name == "GTE":
                    if lo is None or num > lo:
                        lo, lo_inc = num, True
                elif op_name == "LT":
                    if hi is None or num < hi or (num == hi and hi_inc):
                        hi, hi_inc = num, False
                elif op_name == "LTE":
                    if hi is None or num < hi:
                        hi, hi_inc = num, True
            if lo is None or hi is None:
                return True
            if lo > hi:
                return False
            if lo == hi:
                return lo_inc and hi_inc and (lo not in neq_vals)
            if not is_int:
                return True
            int_lo = int(lo) if (lo_inc and lo == math.floor(lo)) else math.floor(lo) + 1
            int_hi = int(hi) if (hi_inc and hi == math.ceil(hi)) else math.ceil(hi) - 1
            if int_lo > int_hi:
                return False
            limit = min(int_hi, int_lo + len(neq_vals))
            cur = int_lo
            while cur <= limit:
                if cur not in neq_vals:
                    return True
                cur += 1
            return False

        def _collect_preds(tree, tbl, col):
            per_group = []
            for sel in tree.find_all(exp.Select):
                groups = _select_col_preds(sel, tbl, col)
                for preds in groups.values():
                    if preds:
                        per_group.append(preds)
            return per_group

        def _is_contradiction(tbl, col, val, is_int):
            if col == "*":
                return False
            for tree in (old_tree, new_tree):
                for preds in _collect_preds(tree, tbl, col):
                    if not _holds_for_value(preds, val) and not _holds_for_any(preds, is_int):
                        return True
            return False

        def _group_cols_for_table(tbl):
            cols_map = schema.get(tbl) or {}
            tbl_low = tbl.lower()
            found = []
            seen_gc = set()
            for tree in (old_tree, new_tree):
                for sel in tree.find_all(exp.Select):
                    grp = sel.args.get("group")
                    if grp is None:
                        continue
                    amap, single = _alias_map(sel)
                    sel_exprs = sel.expressions or []
                    for gexpr in grp.expressions or ():
                        node = gexpr
                        while isinstance(node, exp.Paren):
                            node = node.this
                        if isinstance(node, exp.Literal) and node.is_number:
                            try:
                                idx = int(node.this) - 1
                                if 0 <= idx < len(sel_exprs):
                                    node = sel_exprs[idx]
                                    if isinstance(node, exp.Alias):
                                        node = node.this
                                    while isinstance(node, exp.Paren):
                                        node = node.this
                            except Exception:
                                continue
                        if not isinstance(node, exp.Column):
                            continue
                        if node.table:
                            qual = amap.get(node.table.lower(), node.table.lower())
                            if qual != tbl_low:
                                continue
                        elif single and single != tbl_low:
                            continue
                        rc = _resolve_col(cols_map, node.name)
                        if rc is not None and rc not in seen_gc:
                            seen_gc.add(rc)
                            found.append(rc)
            return found

        def _non_null_fill(tbl, col, rows):
            for r in rows:
                if r.get(col) is not None:
                    return r[col]
            if isinstance(base, dict):
                for r in base.get(tbl) or ():
                    if isinstance(r, dict) and r.get(col) is not None:
                        return r[col]
            col_type = (schema.get(tbl) or {}).get(col)
            return _default_for_type(col_type)

        def _coerce_num(v, is_int):
            if is_int:
                if isinstance(v, int) and not isinstance(v, bool):
                    return v
                if float(v).is_integer():
                    return int(v)
                return int(math.floor(v))
            if isinstance(v, float) and v.is_integer():
                return int(v)
            return v

        def _sum_values(tbl, col, val, is_int):
            all_preds = []
            for tree in (old_tree, new_tree):
                for preds in _collect_preds(tree, tbl, col):
                    all_preds.extend(preds)
            if is_int or isinstance(val, int) or (isinstance(val, float) and val.is_integer()):
                total = _coerce_num(val, True)
                if not all_preds or _holds_for_value(all_preds, total):
                    return [total]
                for k in range(2, 7):
                    q, r = divmod(total, k)
                    parts = [q + (1 if i < r else 0) for i in range(k)]
                    if all(_holds_for_value(all_preds, x) for x in parts):
                        return parts
                return [total]
            return [val]

        def _agg_variants(tbl, col, fn, thr, is_int):
            if not _is_num(thr):
                return []
            if isinstance(thr, float) and not math.isfinite(thr):
                return []
            pts = [("at", thr), ("below", thr - 1), ("above", thr + 1)]
            variants = []
            if fn in ("min", "max"):  # first, so the budget keeps it: one group whose MIN passes and MAX fails
                variants.append(("spread", 2, [_coerce_num(thr - 1, is_int), _coerce_num(thr + 1, is_int)]))
            for tag, v in pts:
                if fn == "sum":
                    vals = _sum_values(tbl, col, v, is_int)
                    variants.append((tag, len(vals), vals))
                elif fn == "avg":
                    if is_int:
                        if isinstance(v, float) and not v.is_integer():
                            if abs(v * 2 - round(v * 2)) < 1e-9:
                                vals = [int(math.floor(v)), int(math.ceil(v))]
                            else:
                                rv = int(round(v))
                                vals = [rv, rv]
                        else:
                            iv = int(v)
                            vals = [iv, iv]
                    else:
                        nv = int(v) if isinstance(v, float) and v.is_integer() else v
                        vals = [nv, nv]
                    variants.append((tag, 2, vals))
                elif fn in ("min", "max"):
                    nv = _coerce_num(v, is_int)
                    variants.append((tag, 1, [nv]))
                elif fn == "count":
                    n_rows = max(0, min(6, int(math.floor(v))))
                    variants.append((tag, n_rows, None))
                else:
                    return []
            return variants

        def _apply_legalize(tbls):
            if specs:
                try:
                    res = legalize(tbls, specs)
                    if isinstance(res, dict):
                        return res
                except Exception:
                    return tbls
            return tbls

        out = []
        seen_targets = set()
        seen_tables = set()
        unplanted = []
        targets_count = 0
        for t in targets or ():
            if len(out) >= max_inputs:
                break
            agg = t.agg_dict
            agg_key = None if agg is None else tuple(sorted((str(k), _val_key(v)) for k, v in agg.items()))
            col = t.column or ""
            if col == "*" and agg is not None:
                if t.table:
                    pairs = [(t.table, "*")] if t.table in schema else []
                else:
                    pairs = [(tbl, "*") for tbl in schema]
            elif t.table:
                rc = _resolve_col(schema.get(t.table) or {}, col) if t.table in schema else None
                pairs = [(t.table, rc)] if rc is not None else []
            else:
                pairs = []
                for tbl, cols_map in schema.items():
                    rc = _resolve_col(cols_map or {}, col)
                    if rc is not None:
                        pairs.append((tbl, rc))
            if not pairs:
                tkey = (t.table, col, _val_key(t.value), agg_key)
                if tkey not in seen_targets:
                    seen_targets.add(tkey)
                    targets_count += 1
                    unplanted.append((t.table, col, t.value, "no_table"))
                continue
            for tbl, rc in pairs:
                if len(out) >= max_inputs:
                    break
                tkey = (tbl, rc, _val_key(t.value), agg_key)
                if tkey in seen_targets:
                    continue
                seen_targets.add(tkey)
                targets_count += 1
                is_int = False if rc == "*" else _is_int_col((schema.get(tbl) or {}).get(rc))
                if _is_contradiction(tbl, rc, t.value, is_int):
                    unplanted.append((tbl, rc, t.value, "contradiction"))
                    continue
                col_kind = None if rc == "*" else (schema.get(tbl) or {}).get(rc)
                plant_value = t.value if agg is None else (
                    None if str(agg.get("fn") or "").lower() == "count" else agg.get("threshold"))
                if col_kind is not None and not _fits_kind(col_kind, plant_value):
                    unplanted.append((tbl, rc, t.value, "type"))
                    continue
                if agg is None:
                    got_rows = False
                    for k in (1, 2, 3):
                        if len(out) >= max_inputs:
                            break
                        ov = {rc: [t.value] * k}
                        for c2, v2 in (t.context or ()):
                            r2 = _resolve_col(schema.get(tbl) or {}, c2)
                            if r2 is not None and r2 != rc and _fits_kind((schema.get(tbl) or {}).get(r2), v2):
                                ov[r2] = [v2] * k
                        tables = skeleton_rows(schema, specs, classes, old_sql, new_sql, dialect, base, tbl, k,
                                               overrides=ov)
                        if not isinstance(tables, dict) or not tables or tbl not in tables or not tables[tbl]:
                            continue
                        if any(not isinstance(r, dict) or rc not in r for r in tables[tbl]):
                            continue
                        got_rows = True
                        tables = _apply_legalize(tables)
                        key = json.dumps(tables, sort_keys=True, default=str)
                        if key in seen_tables:
                            continue
                        seen_tables.add(key)
                        out.append((f"plant {t.source}: {tbl}.{rc} = {t.value!r} (group of {k})", tables))
                    if not got_rows and len(out) < max_inputs:
                        unplanted.append((tbl, rc, t.value, "no_rows"))
                else:
                    fn = str(agg.get("fn") or "").lower()
                    op = str(agg.get("op") or "")
                    thr = agg.get("threshold")
                    if t.values is not None:
                        variants = [("pdiff", len(t.values), None if rc == "*" else list(t.values))]  # Claude: no override on "*"
                    else:
                        variants = _agg_variants(tbl, rc, fn, thr, is_int)
                    if not variants:
                        continue
                    gcols = _group_cols_for_table(tbl)
                    got_rows = False
                    for tag, n_rows, vals in variants:
                        if len(out) >= max_inputs:
                            break
                        if n_rows == 0:
                            tables = _apply_legalize({tbl: []})
                            got_rows = True
                        else:
                            overrides = None if vals is None else {rc: list(vals)}
                            tables = skeleton_rows(schema, specs, classes, old_sql, new_sql, dialect, base,
                                                   tbl, n_rows, overrides=overrides)
                            if not isinstance(tables, dict) or not tables or tbl not in tables or not tables[tbl]:
                                continue
                            if rc != "*" and any(not isinstance(r, dict) or rc not in r for r in tables[tbl]):
                                continue
                            rows = [dict(r) for r in tables[tbl]]
                            if fn == "count" and rc != "*":
                                fill = _non_null_fill(tbl, rc, rows)
                                for r in rows:
                                    if r.get(rc) is None:
                                        r[rc] = fill
                            for gc in gcols:
                                if gc == rc and vals is not None:
                                    continue
                                gval = _non_null_fill(tbl, gc, rows)
                                for r in rows:
                                    if len(rows) > 1 or r.get(gc) is None:
                                        r[gc] = gval
                            tables = dict(tables)
                            tables[tbl] = rows
                            got_rows = True
                            tables = _apply_legalize(tables)
                        key = json.dumps(tables, sort_keys=True, default=str)
                        if key in seen_tables:
                            continue
                        seen_tables.add(key)
                        out.append((f"plant agg: {fn}({rc}) {op} {thr} {tag}", tables))
                    if not got_rows and len(out) < max_inputs:
                        unplanted.append((tbl, rc, t.value, "no_rows"))
        # MIN/MAX spread groups go first: the budget keeps the first planted inputs, and these are the only ones
        # that tell MIN from MAX when the other planted rows are bound values
        out = [x for x in out if x[0].endswith(" spread")] + [x for x in out if not x[0].endswith(" spread")]
        if isinstance(report, dict):
            report["targets"] = targets_count
            report["inputs"] = len(out)
            report["unplanted"] = unplanted
        return out
    except Exception:
        return []


def tie_inputs(schema, specs, classes, old_sql, new_sql, dialect, base, max_rows: int = 12) -> list:
    """Rows that tie on the ORDER BY key at the LIMIT edge (planner only).

    When the old or new query ends in ORDER BY ... LIMIT n and the two ORDER BY lists differ, plant n+1 rows with
    the same value in the first ORDER BY column and distinct values in a tie-break column, inserted once in
    descending and once in ascending order. A dropped or changed tie-break then shows as a different top n."""
    try:
        import sqlglot
        from sqlglot import exp

        def shape(sql):
            tree = sqlglot.parse_one(sql, read=dialect or None)
            sel = tree if isinstance(tree, exp.Select) else tree.find(exp.Select)
            if sel is None:
                return None
            order, limit = sel.args.get("order"), sel.args.get("limit")
            if order is None or limit is None:
                return None
            try:
                n = int(limit.expression.this) if limit.expression is not None else int(limit.this)
            except Exception:
                return None
            keys = [o.this for o in order.expressions]
            tables = [t.name for t in sel.find_all(exp.Table)]
            return n, keys, tables

        so, sn = shape(old_sql), shape(new_sql)
        if so is None and sn is None:
            return []
        if so is not None and sn is not None and [k.sql() for k in so[1]] == [k.sql() for k in sn[1]]:
            return []
        n, keys, tables = so or sn
        other = (sn if so is not None else so) or (n, [], tables)
        if n <= 0 or n + 1 > max_rows:
            return []
        lookup = {t.lower(): t for t in schema}
        cand = [lookup[t.lower()] for t in tables if t.lower() in lookup]
        if len(set(cand)) != 1:
            return []  # one base table only, so the planted rows are the rows sorted
        tbl = cand[0]
        cols = {c.lower(): c for c in schema[tbl]}

        def colname(e):
            return cols.get(e.name.lower()) if isinstance(e, exp.Column) else None

        sort_col = next((colname(k) for k in keys if colname(k)), None)
        if sort_col is None:
            return []
        names = {k.sql() for k in keys} ^ {k.sql() for k in other[1]}
        tie_col = next((colname(k) for k in keys + list(other[1]) if k.sql() in names and colname(k)
                        and colname(k) != sort_col), None)
        if tie_col is None:
            ints = [c for c, k in schema[tbl].items() if c != sort_col and str(k).split("(")[0].strip().lower()
                    in _INT_TYPES]
            tie_col = next((c for c in ints if c.lower().endswith("id")), ints[0] if ints else None)
        if tie_col is None:
            return []
        k = n + 1
        sv = None
        if base and base.get(tbl):
            sv = base[tbl][0].get(sort_col)
        if sv is None or not _fits_kind(schema[tbl][sort_col], sv):
            return []
        if str(schema[tbl][tie_col]).split("(")[0].strip().lower() in _INT_TYPES:
            down = list(range(k, 0, -1))
        else:
            down = [f"t{i:02d}" for i in range(k, 0, -1)]
        out = []
        for tag, vals in (("descending", down), ("ascending", list(reversed(down)))):
            tables_ = skeleton_rows(schema, specs, classes, old_sql, new_sql, dialect, base, tbl, k,
                                    overrides={sort_col: [sv] * k, tie_col: vals})
            if isinstance(tables_, dict) and tables_.get(tbl):
                out.append((f"plant ties: {tbl}.{sort_col} tied on {k} rows, {tie_col} {tag}", tables_))
        return out
    except Exception:
        return []


def pad_targets(schema, old_sql, new_sql, dialect) -> list:
    """Padded and upper-case copies of string literals compared to a column (planner only).

    For `col = 'wire'` (or IN) in either query, plant ' wire', 'wire ' and 'WIRE' in every base-table column of that
    name, so a TRIM, UPPER or LOWER added or removed upstream (in a CTE or subquery) changes the result."""
    try:
        import sqlglot
        from sqlglot import exp
        pairs = []
        for sql in (old_sql, new_sql):
            for node in sqlglot.parse_one(sql, read=dialect or None).find_all(exp.EQ, exp.In):
                col = node.this if isinstance(node.this, exp.Column) else None
                lits = []
                if isinstance(node, exp.EQ):
                    a, b = node.this, node.expression
                    if isinstance(b, exp.Column) and isinstance(a, exp.Literal):
                        a, b = b, a
                    col = a if isinstance(a, exp.Column) else None
                    lits = [b] if isinstance(b, exp.Literal) and b.is_string else []
                else:
                    lits = [e for e in node.expressions if isinstance(e, exp.Literal) and e.is_string]
                if col is not None:
                    pairs += [(col.name.lower(), lit.this) for lit in lits[:3]]
        out, seen = [], set()
        for cname, s in pairs:
            if not s or s != s.strip():
                continue
            for tbl, cols in schema.items():
                for c, kind in cols.items():
                    if c.lower() != cname or not str(kind).lower().startswith(("text", "varchar", "string", "char")):
                        continue
                    for v in (" " + s, s + " ", s.upper() if s.upper() != s else s.lower()):
                        t = Target(table=tbl, column=c, value=v, source="pad")
                        if t not in seen:
                            seen.add(t)
                            out.append(t)
        return out[:12]
    except Exception:
        return []
