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
    "int": [0, None, 1, -1, 7, 7, 2**31 - 1, -(2**31), 2**63 - 1, -(2**63)],
    "float": [0.0, float("nan"), None, 1.5, -2.25, -0.0, 1e-12, 1e12],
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
    # nested kinds (PySpark): a null value, an empty one, one with a null inside, and map keys that need quoting in SQL text
    "struct": [None, (1, "x"), (None, None), (0, "")],
    "map": [None, {}, {"a": 1}, {"a": 1, "b": None}, {"a`b": 1, "c.d": 2}],
    "array": [None, [], [1, 2], [None], [0, 0]],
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


_INTEGER_LIMITS = re.compile(r"\bsys\.maxsize\b|\biinfo\(")
_PAST_INT64 = [1e20, -1e20]


def source_literals(path: str) -> list:
    """Numeric constants written in a Python source file (for boundary values around them)."""
    import ast
    try:
        source = open(path, encoding="utf-8").read()
        tree = ast.parse(source)
    except (OSError, SyntaxError, ValueError):
        return []
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            if abs(node.value) < 2**31 and node.value not in out:
                out.append(node.value)
    # code that names the integer limits behaves differently past them, where only floats go
    return (_PAST_INT64 if _INTEGER_LIMITS.search(source) else []) + out[:20]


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


def extract_date_cutoffs(source: str, extra_anchors: list | None = None,
                         extra_cutoffs: list | None = None) -> tuple[list[date], list[datetime]]:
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
    # Include date/timestamp arguments passed via FIXWITNESS_ARGS / bind().
    for c in extra_cutoffs or ():
        if isinstance(c, (date, datetime)):
            dt = c if isinstance(c, datetime) else datetime(c.year, c.month, c.day)
            if dt.tzinfo is not None:
                dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
            direct_cutoffs.append(dt)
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
        # Also include 00:00:00 and 23:59:59 on the cutoff day itself for timestamp columns.
        day_start = datetime(cutoff_dt.year, cutoff_dt.month, cutoff_dt.day, 0, 0, 0, tzinfo=timezone.utc)
        day_end = datetime(cutoff_dt.year, cutoff_dt.month, cutoff_dt.day, 23, 59, 59, tzinfo=timezone.utc)
        if day_start not in out_ts:
            out_ts.append(day_start)
        if day_end not in out_ts:
            out_ts.append(day_end)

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
    # value "taken from the first row" (a join or is_in needle) is NULL and tests nothing.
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


_FLOAT_SKEW = (0.0, 0.0, 10.0)       # mean 3.333..., median 0.0
_FLOAT_SKEW_ALT = (1.0, 2.0, 100.0)  # mean 34.333..., median 2.0
_STR_METHODS = {"startswith", "starts_with", "endswith", "ends_with", "contains", "match", "fullmatch", "replace"}
_STR_IN_METHODS = {"isin", "is_in"}


def _col_from_expr(node: ast.AST, col_env: dict[str, str]) -> str | None:
    """Resolve a column name from `df['c']`, `pl.col('c')`, `df.c`, chained methods, or local alias."""
    cur = node
    for _ in range(8):
        if isinstance(cur, ast.Name) and cur.id in col_env:
            return col_env[cur.id]
        if isinstance(cur, ast.Subscript) and isinstance(cur.slice, ast.Constant) and isinstance(cur.slice.value, str):
            if isinstance(cur.value, ast.Name):
                return cur.value.id if False else cur.slice.value
            cur = cur.value
            continue
        if isinstance(cur, ast.Call):
            tail = _call_tail(cur.func)
            if tail == "col" and cur.args and isinstance(cur.args[0], ast.Constant) and isinstance(cur.args[0].value, str):
                return cur.args[0].value
            if isinstance(cur.func, ast.Attribute):
                cur = cur.func.value
                continue
        if isinstance(cur, ast.Attribute):
            if isinstance(cur.value, ast.Name) and cur.attr not in ("str", "dt", "loc", "iloc", "columns", "index"):
                return cur.attr
            cur = cur.value
            continue
        break
    return None


def _keep_str_lit(val: object) -> str | None:
    if not isinstance(val, str):
        return None
    if not val or len(val) > 60 or "\x00" in val or "\n" in val or "\r" in val:
        return None
    if _ISO_DATE_RE.match(val.strip()) or _ISO_TS_RE.match(val.strip()):
        return None
    return val


def harvest_py_strings(source: str) -> tuple[list[str], dict[str, list[str]]]:
    """Harvest string literals from comparisons, string methods, .query(), and dict lookups."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return [], {}
    col_env: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            c = _col_from_expr(node.value, col_env)
            if c:
                col_env[node.targets[0].id] = c

    unassoc: list[str] = []
    by_col: dict[str, list[str]] = {}

    def record(lit: str, col: str | None) -> None:
        if lit not in unassoc:
            unassoc.append(lit)
        if col:
            lst = by_col.setdefault(col, [])
            if lit not in lst:
                lst.append(lit)

    for node in ast.walk(tree):
        if isinstance(node, ast.Compare):
            parts = [node.left, *node.comparators]
            cols = [c for p in parts if (c := _col_from_expr(p, col_env)) is not None]
            target_col = cols[0] if len(cols) == 1 else None
            for p in parts:
                if isinstance(p, ast.Constant) and (lit := _keep_str_lit(p.value)) is not None:
                    record(lit, target_col)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            attr = node.func.attr
            if attr in _STR_METHODS:
                target_col = _col_from_expr(node.func.value, col_env)
                for arg in node.args[:2]:
                    if isinstance(arg, ast.Constant) and (lit := _keep_str_lit(arg.value)) is not None:
                        record(lit, target_col)
            elif attr in _STR_IN_METHODS and node.args:
                target_col = _col_from_expr(node.func.value, col_env)
                arg0 = node.args[0]
                if isinstance(arg0, (ast.List, ast.Tuple, ast.Set)):
                    for elt in arg0.elts:
                        if isinstance(elt, ast.Constant) and (lit := _keep_str_lit(elt.value)) is not None:
                            record(lit, target_col)
            elif attr == "query" and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                for m in re.finditer(r"[\"']([^\"']+)[\"']", node.args[0].value):
                    if (lit := _keep_str_lit(m.group(1))) is not None:
                        record(lit, None)
            elif attr == "get" and node.args and isinstance(node.args[0], ast.Constant):
                # Dict lookup `.get("k")`.
                if not isinstance(node.func.value, ast.Name) or node.func.value.id not in ("df", "pl", "pd"):
                    if (lit := _keep_str_lit(node.args[0].value)) is not None:
                        record(lit, None)
        elif isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant):
            # Dict subscript `params["gold"]` when receiver is not a frame variable.
            if isinstance(node.value, ast.Name) and node.value.id not in ("df", "pl", "pd", "out", "result"):
                if (lit := _keep_str_lit(node.slice.value)) is not None:
                    record(lit, None)

    return unassoc[:24], {k: v[:16] for k, v in by_col.items()}


def _string_variants(lit: str) -> list[str]:
    """Build targeted variants of a harvested string literal."""
    out: list[str] = []

    def add(v: str | None) -> None:
        if v is not None and v not in out:
            out.append(v)

    add(lit)
    add(f" {lit} ")
    add(lit.swapcase())
    if len(lit) > 1:
        add(lit[:-1])
        add(lit[:-1] + ("z" if lit[-1] != "z" else "y"))
    add(lit + "x")
    if "_" in lit:
        add(lit.replace("_", "-"))
    elif "-" in lit:
        add(lit.replace("-", "_"))
    return out


def string_literal_tables(schema: dict, str_literals: list[str], col_literals: dict[str, list[str]]) -> list[Table]:
    """At most 6 small tables placing harvested string literals and variants into string columns."""
    str_cols = [c for c, k in schema.items() if k == "str"]
    if not str_cols or (not str_literals and not col_literals):
        return []
    cols = list(schema)
    per_col: dict[str, list[str]] = {c: [] for c in str_cols}
    matched_lits: set[str] = set()
    for c in str_cols:
        for lit in col_literals.get(c, ()):
            matched_lits.add(lit)
            for v in _string_variants(lit):
                if v not in per_col[c]:
                    per_col[c].append(v)
    fallback_lits = [lit for lit in str_literals if lit not in matched_lits]
    for lit in fallback_lits:
        for v in _string_variants(lit):
            for c in str_cols:
                if v not in per_col[c]:
                    per_col[c].append(v)
    active = {c: vs[:24] for c, vs in per_col.items() if vs}
    if not active:
        return []

    def base_cell(c: str, idx: int):
        k = schema[c]
        if k == "str":
            return f"k{idx}"
        if k == "int":
            return idx + 1
        if k == "float":
            return float(idx) + 2.5
        if k == "decimal":
            return Decimal(idx + 2)
        if k == "bool":
            return idx % 2 == 0
        if k == "date":
            return date(2024, 1, 1) + timedelta(days=idx)
        return datetime(2024, 1, 1, tzinfo=timezone.utc) + timedelta(hours=idx)

    max_len = max(len(vs) for vs in active.values())
    chunk = 8
    out: list[Table] = []
    for start in range(0, max_len, chunk):
        if len(out) >= 6:
            break
        nrows = min(chunk, max_len - start)
        rows = []
        for r in range(nrows):
            idx = start + r
            rows.append(tuple(active[c][idx % len(active[c])] if c in active else base_cell(c, idx) for c in cols))
        out.append(Table(cols, rows))
    return out[:6]


def float_skew_tables(schema: dict) -> list[Table]:
    """At most 2 repeated-key tables with skewed float values so mean and median differ."""
    if not any(k == "float" for k in schema.values()):
        return []
    cols = list(schema)
    key_cands = [c for c in cols if schema[c] in ("str", "int")] or [cols[0]]
    out: list[Table] = []
    for t_idx, key in enumerate(key_cands[:2]):
        skew = _FLOAT_SKEW if t_idx == 0 else _FLOAT_SKEW_ALT
        key_vals = [f"g{i}" for i in range(2)] if schema[key] == "str" else ([1, 2] if schema[key] == "int" else [1.0, 2.0])
        rows = []
        for kv in key_vals:
            for j in range(3):
                row = []
                for c in cols:
                    k = schema[c]
                    if c == key:
                        row.append(kv)
                    elif k == "float":
                        row.append(skew[j])
                    elif k == "int":
                        row.append(j + 1)
                    elif k == "str":
                        row.append(f"v{j}")
                    elif k == "decimal":
                        row.append(Decimal(j + 1))
                    elif k == "bool":
                        row.append(j % 2 == 0)
                    elif k == "date":
                        row.append(date(2024, 1, 1) + timedelta(days=j))
                    else:
                        row.append(datetime(2024, 1, 1, tzinfo=timezone.utc) + timedelta(hours=j))
                rows.append(tuple(row))
        out.append(Table(cols, rows))
    return out[:2]


_BIG_INTS = (10**18 - 1, 2**53 + 1, 10**15 - 1, 7)   # just under a power of ten / past exact float range: float64 rounds across the boundary


def big_int_tables(schema: dict) -> list[Table]:
    """One small table whose int columns hold values that a float64 round trip changes (999999999999999999 becomes
    1e18, so its leading digit flips). Found by reading a real tsfresh fix (benford_correlation) that every other input missed."""
    if not any(k == "int" for k in schema.values()):
        return []
    cols = list(schema)
    rows = []
    for j in range(len(_BIG_INTS)):
        row = []
        for c in cols:
            k = schema[c]
            if k == "int":
                row.append(_BIG_INTS[(j + cols.index(c)) % len(_BIG_INTS)])
            elif k == "float":
                row.append(j + 0.5)
            elif k == "str":
                row.append(f"v{j % 2}")
            elif k == "bool":
                row.append(j % 2 == 0)
            elif k == "date":
                row.append(date(2024, 1, 1) + timedelta(days=j))
            elif k == "timestamp":
                row.append(datetime(2024, 1, 1, tzinfo=timezone.utc) + timedelta(hours=j))
            else:
                return []
        rows.append(tuple(row))
    return [Table(cols, rows)]


_DENSE_FLOATS = (0.0005, 0.0015, 0.0025, 0.00049, -0.0005, 2.675, 1.005, 0.125, 7.5, -1.5, 0.4999, 1234.5678)


def tie_and_dense_tables(schema: dict) -> list[Table]:
    """Small NaN-free, NULL-free tables for rank/sort/round logic:
    - one table per int/float/str column (at most 3) whose values tie in pairs while every other column differs row
      to row in reverse order, so a sort/nlargest/rank without a full tie-break returns another order;
    - one table of non-null fractional floats (values that sit on a rounding or truncation boundary after x1000 or
      x100), so round-then-cast code runs on many inputs even when NaN inputs crash the old code.
    Added after the existing tables; they change no existing input."""
    cols = list(schema)
    out: list[Table] = []

    def cell(c: str, i: int, tie: bool):
        k = schema[c]
        if k == "int":
            return (i // 2 + 1) if tie else 4 - i
        if k == "float":
            return float(i // 2) + 0.5 if tie else 4.0 - i + 0.25
        if k == "str":
            return f"t{i // 2}" if tie else f"s{3 - i}"
        if k == "bool":
            return i % 2 == 0
        if k == "decimal":
            return Decimal(4 - i)
        if k == "date":
            return date(2024, 1, 1) + timedelta(days=3 - i)
        return datetime(2024, 1, 1, tzinfo=timezone.utc) + timedelta(hours=3 - i)

    tie_cols = [c for c in cols if schema[c] in ("int", "float", "str")][:3]
    for tc in tie_cols:
        out.append(Table(cols, [tuple(cell(c, i, c == tc) for c in cols) for i in range(4)]))
    if any(k == "float" for k in schema.values()):
        rows = []
        for i, v in enumerate(_DENSE_FLOATS):
            rows.append(tuple(v if schema[c] == "float" else
                              (i + 1 if schema[c] == "int" else cell(c, i % 4, False)) for c in cols))
        out.append(Table(cols, rows))
    return out
