"""Targeted input generation: the edge cases a sample of real rows usually lacks.

Given a schema (column -> kind from adapter.KINDS) and an optional sample table, it
returns small deterministic tables that contain nulls, duplicates, boundary values,
empty strings, zero, negative values, timezone-aware timestamps, and an empty table.
Deterministic: the same schema and sample always give the same inputs, so a proof can
be replayed exactly.
"""

from __future__ import annotations

import ast
import calendar
import math
import random
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from .adapter import KINDS, Table

_VALUES = {
    "int": [None, 0, 1, -1, 2**31 - 1, -(2**31), 7, 7, 2**63 - 1, -(2**63)],
    "float": [None, 0.0, -0.0, 1.5, -2.25, 1e-12, 1e12, float("nan")],
    "str": [None, "", " ", "a", "A", "Ω", "null", "0"],
    "bool": [None, True, False],
    "date": [None, date(1970, 1, 1), date(2024, 2, 29), date(9999, 12, 31)],
    "timestamp": [
        None,
        datetime(2024, 3, 31, 1, 30),
        datetime(2024, 3, 31, 1, 30, tzinfo=timezone.utc),
        datetime(2024, 3, 31, 1, 30, tzinfo=timezone(timedelta(hours=2))),
    ],
    "decimal": [None, Decimal("0"), Decimal("-0.01"), Decimal("1234567.89")],
}


def _literal_values(literals) -> list:
    """Each numeric literal from the code, with its neighbours: x, x-1 and x+1.

    A comparison such as `x > 2**40` changes meaning exactly at the literal, so the
    literal and its neighbours are the inputs that reveal a changed threshold.
    """
    out = []
    for lit in literals:
        if isinstance(lit, bool) or not isinstance(lit, (int, float)):
            continue
        if isinstance(lit, int):
            out.extend([lit - 1, lit, lit + 1])
        else:
            out.extend([lit, math.nextafter(lit, -math.inf), math.nextafter(lit, math.inf)])
    return out


def source_literals(path: str) -> list:
    """Numeric constants written in a Python source file (for boundary values around them)."""
    import ast
    try:
        tree = ast.parse(open(path, encoding="utf-8").read())
    except (OSError, SyntaxError, ValueError):
        return []
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            if abs(node.value) < 2**31 and node.value not in out:
                out.append(node.value)
    return out[:20]


_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ISO_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}")
_OFFSET_CALLS = {"DateOffset", "Timedelta", "timedelta", "duration", "relativedelta"}
_DATE_CTOR_CALLS = {"date", "datetime", "Timestamp", "to_datetime"}
_UNIT_MAP = {"d": "days", "day": "days", "days": "days", "w": "weeks", "week": "weeks", "weeks": "weeks",
             "h": "hours", "hr": "hours", "hour": "hours", "hours": "hours", "m": "minutes", "min": "minutes",
             "minutes": "minutes", "s": "seconds", "sec": "seconds", "seconds": "seconds"}


def _call_tail(func: ast.AST) -> str:
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return ""


def _eval_num(node, env: dict):
    if node is None:
        return None
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.Name) and node.id in env and isinstance(env[node.id], (int, float)):
        return env[node.id]
    if isinstance(node, ast.UnaryOp):
        v = _eval_num(node.operand, env)
        if v is None:
            return None
        if isinstance(node.op, ast.USub):
            return -v
        if isinstance(node.op, ast.UAdd):
            return +v
    if isinstance(node, ast.BinOp):
        lhs, rhs = _eval_num(node.left, env), _eval_num(node.right, env)
        if lhs is None or rhs is None:
            return None
        if isinstance(node.op, ast.Add):
            return lhs + rhs
        if isinstance(node.op, ast.Sub):
            return lhs - rhs
        if isinstance(node.op, ast.Mult):
            return lhs * rhs
        if isinstance(node.op, ast.FloorDiv) and rhs != 0:
            return lhs // rhs
        if isinstance(node.op, ast.Div) and rhs != 0:
            return lhs / rhs
    return None


def _parse_iso_temporal(text: str):
    s = text.strip()
    try:
        if _ISO_DATE_RE.match(s):
            return date.fromisoformat(s)
        if _ISO_TS_RE.match(s):
            return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return None


def _eval_temporal(node, env: dict):
    if node is None:
        return None
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return _parse_iso_temporal(node.value)
    if isinstance(node, ast.Name) and node.id in env and isinstance(env[node.id], (date, datetime)):
        return env[node.id]
    if isinstance(node, ast.Call):
        tail = _call_tail(node.func)
        if tail in _DATE_CTOR_CALLS:
            if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                return _parse_iso_temporal(node.args[0].value)
            nums = [_eval_num(a, env) for a in node.args]
            if len(nums) >= 3 and all(isinstance(x, int) for x in nums[:3]):
                try:
                    if tail == "date":
                        return date(nums[0], nums[1], nums[2])
                    rest = [int(x) for x in nums[3:7] if isinstance(x, int)]
                    return datetime(nums[0], nums[1], nums[2], *rest)
                except ValueError:
                    return None
    return None


def _shift_months(dt: datetime, months: int) -> datetime:
    total = (dt.year * 12 + (dt.month - 1)) + months
    y, m0 = divmod(total, 12)
    m = m0 + 1
    return dt.replace(year=y, month=m, day=min(dt.day, calendar.monthrange(y, m)[1]))


def _parse_offset_call(call: ast.Call, env: dict):
    tail = _call_tail(call.func)
    if tail not in _OFFSET_CALLS and tail != "to_timedelta":
        return None
    units: dict = {}
    if tail == "to_timedelta":
        if not call.args:
            return None
        val = _eval_num(call.args[0], env)
        if val is None:
            return None
        unit_str = "D"
        for kw in call.keywords:
            if kw.arg == "unit" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                unit_str = kw.value.value
        mapped = _UNIT_MAP.get(unit_str.lower())
        if mapped:
            units[mapped] = val
        return units or None
    pos_names = ("days", "seconds", "microseconds", "milliseconds", "minutes", "hours", "weeks")
    for idx, arg in enumerate(call.args):
        if idx == 0 and isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            m = re.fullmatch(r"\s*([+-]?\d+(?:\.\d+)?)\s*([A-Za-z]+)\s*", arg.value)
            if m:
                mapped = _UNIT_MAP.get(m.group(2).lower())
                if mapped:
                    units[mapped] = float(m.group(1))
            continue
        if idx < len(pos_names):
            v = _eval_num(arg, env)
            if v is not None:
                units[pos_names[idx]] = v
    for kw in call.keywords:
        if kw.arg in ("years", "months", "weeks", "days", "hours", "minutes", "seconds"):
            v = _eval_num(kw.value, env)
            if v is not None:
                units[kw.arg] = v
    return units or None


def extract_date_cutoffs(source: str, extra_anchors: list | None = None) -> tuple[list[date], list[datetime]]:
    """Dates/timestamps straddling computed cutoffs (cutoff - 1 unit, tie, cutoff + 1 unit), from offset calls in the source."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return [], []
    env: dict = {}
    for node in ast.walk(tree):
        target = value = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            target, value = node.targets[0].id, node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            target, value = node.target.id, node.value
        if target is not None:
            v = _eval_num(value, env)
            if v is None:
                v = _eval_temporal(value, env)
            if v is not None:
                env[target] = v
    parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
    anchors: list = [date(2024, 1, 1)]
    for a in extra_anchors or ():
        if isinstance(a, (date, datetime)) and a not in anchors:
            anchors.append(a)
    direct_cutoffs: list[datetime] = []
    offsets: list = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            units = _parse_offset_call(node, env)
            if units:
                p = parents.get(node)
                if isinstance(p, ast.BinOp) and isinstance(p.op, ast.Sub) and p.right is node:
                    signs = (-1,)
                elif isinstance(p, ast.BinOp) and isinstance(p.op, ast.Add):
                    signs = (1,)
                else:
                    signs = (-1, 1)
                offsets.append((signs, units))
        elif isinstance(node, ast.Compare):
            for part in [node.left, *node.comparators]:
                tval = _eval_temporal(part, env)
                if tval is not None:
                    dt = tval if isinstance(tval, datetime) else datetime(tval.year, tval.month, tval.day)
                    if dt.tzinfo is not None:
                        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
                    direct_cutoffs.append(dt)
    if not offsets and not direct_cutoffs:
        return [], []
    for node in ast.walk(tree):
        tval = _eval_temporal(node, env)
        if tval is not None and tval not in anchors and len(anchors) < 4:
            anchors.append(tval)
    out_dates: list[date] = []
    out_ts: list[datetime] = []

    def add_straddle(cutoff_dt: datetime, step: timedelta):
        for delta in (-step, timedelta(0), step):
            cand = cutoff_dt + delta
            if cand.date() not in out_dates:
                out_dates.append(cand.date())
            ts = cand.replace(tzinfo=timezone.utc)
            if ts not in out_ts:
                out_ts.append(ts)

    for dt in direct_cutoffs:
        add_straddle(dt, timedelta(days=1))
    for anchor in anchors[:4]:
        base_dt = anchor if isinstance(anchor, datetime) else datetime(anchor.year, anchor.month, anchor.day)
        if base_dt.tzinfo is not None:
            base_dt = base_dt.astimezone(timezone.utc).replace(tzinfo=None)
        for signs, units in offsets:
            step = (timedelta(seconds=1) if units.get("seconds") else timedelta(minutes=1) if units.get("minutes")
                    else timedelta(hours=1) if units.get("hours") else timedelta(days=1))
            for sgn in signs:
                cur = base_dt
                months = int(round(sgn * (units.get("years", 0) * 12 + units.get("months", 0))))
                if months:
                    cur = _shift_months(cur, months)
                cur = cur + timedelta(weeks=sgn * float(units.get("weeks", 0)), days=sgn * float(units.get("days", 0)),
                                      hours=sgn * float(units.get("hours", 0)), minutes=sgn * float(units.get("minutes", 0)),
                                      seconds=sgn * float(units.get("seconds", 0)))
                add_straddle(cur, step)
    return out_dates[:18], out_ts[:18]


def date_cutoff_tables(schema: dict, extra_dates: list, extra_ts: list) -> list[Table]:
    """At most 2 targeted tables covering straddling cutoff dates (unique keys + grouped keys)."""
    has_date = any(k == "date" for k in schema.values())
    has_ts = any(k == "timestamp" for k in schema.values())
    if not (has_date or has_ts) or not (extra_dates or extra_ts):
        return []
    d_vals = extra_dates or [ts.date() for ts in extra_ts]
    t_vals = extra_ts or [datetime(d.year, d.month, d.day, tzinfo=timezone.utc) for d in extra_dates]
    n_vals = max(len(d_vals) if has_date else 0, len(t_vals) if has_ts else 0)
    cols = list(schema)

    def cell(c: str, idx: int):
        k = schema[c]
        if k == "date":
            return d_vals[idx % len(d_vals)]
        if k == "timestamp":
            return t_vals[idx % len(t_vals)]
        if k == "int":
            return idx + 1
        if k == "float":
            return float(idx) + 1.5
        if k == "decimal":
            return Decimal(idx + 1)
        if k == "bool":
            return idx % 2 == 0
        return f"k{idx}"

    return [Table(cols, [tuple(cell(c, i) for c in cols) for i in range(n_vals)]),
            Table(cols, [tuple(cell(c, i // 2) for c in cols) for i in range(n_vals * 2)])]


def _column_pool(kind: str, sample_values: list, literals=()) -> list:
    if kind not in KINDS:
        raise ValueError(f"unknown kind {kind!r}; expected one of {', '.join(KINDS)}")
    pool = list(_VALUES[kind])
    lits = literals
    if kind == "int":  # a fractional literal cannot be an int value
        lits = [int(v) for v in literals if isinstance(v, int) or (isinstance(v, float) and v.is_integer())]
    extra = _literal_values(lits) if kind in ("int", "float", "decimal") else []
    for v in list(sample_values) + extra:
        if v not in pool:
            pool.append(v)
    return pool


def generate_inputs(schema: dict, sample: Table | None = None, n: int = 3,
                    literals=()) -> list[Table]:
    """Return generated tables for `schema`. Always includes an empty table first."""
    if not schema:
        raise ValueError("schema must name at least one column")
    cols = list(schema)
    sample_cols = {c: [] for c in cols}
    if sample is not None:
        for i, c in enumerate(cols):
            if c in sample.columns:
                j = sample.columns.index(c)
                sample_cols[c] = [row[j] for row in sample.rows][:50]
    pools = {c: _column_pool(schema[c], sample_cols[c], literals) for c in cols}

    tables = [Table(cols, [])]
    width = max(len(p) for p in pools.values())
    for k in range(max(1, n)):
        # Rotate each column by a different step so rows mix values, not just repeat one.
        rows = []
        for i in range(width):
            row = tuple(pools[c][(i * (k + 1) + idx) % len(pools[c])] for idx, c in enumerate(cols))
            rows.append(row)
        # A duplicate of the first row checks that deduplication matters.
        rows.append(rows[0])
        tables.append(Table(cols, rows))

    # Many small random tables (1 to 6 rows, values drawn from the same pools, NULL-heavy, keys repeated).
    # The tables above are few and wide; short random ones find differences that need a particular combination
    # of NULLs/ties/duplicates in two or three rows. Seeded, so a replay gets the same tables.
    rng = random.Random(1337)
    for _ in range(RANDOM_TABLES):
        nrows = rng.randint(1, 6)
        nullp = rng.choice((0.0, 0.25, 0.5))
        small = {c: pools[c][: rng.randint(2, len(pools[c]))] for c in cols}   # a short pool makes keys repeat
        rows = [tuple(None if rng.random() < nullp else rng.choice(small[c]) for c in cols) for _ in range(nrows)]
        tables.append(Table(cols, rows))
    # A table whose first row holds no NULL. Row 0 of the other tables is often the NULL entry of a pool, so a
    # value "taken from the first row" (a join or is_in needle) is NULL and tests nothing (Gate 1 C13).
    nonnull = {c: [v for v in pools[c] if v is not None] or pools[c] for c in cols}
    tables.append(Table(cols, [tuple(nonnull[c][(i + idx) % len(nonnull[c])] for idx, c in enumerate(cols))
                               for i in range(width)]))
    # (kept before the ordered and repeated-key tables: tests address those two by position from the end)
    # Integer columns: a repeated key whose other int values are skewed (0, 0, 10), so a mean and a median differ
    # (the pool values 0, 1, -1 have equal mean and median).
    if any(schema[c] == "int" for c in cols):
        tables.append(_repeated_key_table(cols, pools, skew_ints=schema))
    # Key lookups: bind() passes the integer 2 for a parameter named like a column, but no pool holds 2. One table
    # repeats 2 in the key-like int columns, with differing values elsewhere (first/last/sum of the matching rows).
    bound = _bound_key_table(cols, schema, pools)
    if bound is not None:
        tables.append(bound)
    # Ordered, distinct time values: a sorted series where each row has a new instant.
    # Without it, a column holding one instant hides order-dependent results (pandas #59350).
    tables.append(_ordered_table(cols, schema, pools, rows=max(4, width)))
    # Repeated key: the first column repeats with different values elsewhere, so
    # per-key logic (last-wins, groupby, dedupe) is exercised.
    tables.append(_repeated_key_table(cols, pools))
    # The group key is often not the first column: repeat each string column as a key too.
    for c in cols[1:]:
        if schema[c] == "str":
            tables.append(_repeated_key_table(cols, pools, c))
    return tables


RANDOM_TABLES = 60


def _ordered_table(cols: list, schema: dict, pools: dict, rows: int) -> Table:
    """Rows sorted by every temporal column, each with a distinct value, in ascending order."""
    temporal = [c for c in cols if schema[c] in ("date", "timestamp")]
    base_ts = datetime(2024, 1, 1, tzinfo=timezone.utc)
    base_date = date(2024, 1, 1)
    out = []
    for i in range(rows):
        row = []
        for c in cols:
            if c in temporal and schema[c] == "timestamp":
                row.append(base_ts + timedelta(hours=i))
            elif c in temporal and schema[c] == "date":
                row.append(base_date + timedelta(days=i))
            else:
                pool = pools[c]
                row.append(pool[i % len(pool)])
        out.append(tuple(row))
    return Table(cols, out)


_SKEW = (0, 0, 10)   # mean 3.33, median 0


def _repeated_key_table(cols: list, pools: dict, key: str | None = None, skew_ints: dict | None = None) -> Table:
    """One column is a key repeated across rows with different other values. With `skew_ints` (the schema), the
    other integer columns take the skewed values 0, 0, 10 instead."""
    key = key or cols[0]
    out = []
    for key_value in pools[key][:3]:
        for j in range(3):
            row = []
            for c in cols:
                pool = pools[c]
                if c == key:
                    row.append(key_value)
                elif skew_ints is not None and skew_ints[c] == "int":
                    row.append(_SKEW[j])
                else:
                    row.append(pool[(j + 1) % len(pool)])
            out.append(tuple(row))
    return Table(cols, out)


def _bound_key_table(cols: list, schema: dict, pools: dict) -> Table | None:
    """Three rows whose key-like integer columns hold 2 (the value callargs.bind passes for a parameter named like
    that column); the other columns differ row to row. None when no column is a key-like int."""
    keys = [c for c in cols if schema[c] == "int" and re.search(r"(^id$|_id$|key)", c, re.I)]
    if not keys:
        return None
    nonnull = {c: [v for v in pools[c] if v is not None] or pools[c] for c in cols}
    rows = []
    for j in range(3):
        rows.append(tuple(2 if c in keys else (_SKEW[j] if schema[c] == "int" else nonnull[c][(j + idx) % len(nonnull[c])])
                          for idx, c in enumerate(cols)))
    return Table(cols, rows)
