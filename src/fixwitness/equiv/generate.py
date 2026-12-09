"""Targeted input generation: the edge cases a sample of real rows usually lacks.

Given a schema (column -> kind from adapter.KINDS) and an optional sample table, it
returns small deterministic tables that contain nulls, duplicates, boundary values,
empty strings, zero, negative values, timezone-aware timestamps, and an empty table.
Deterministic: the same schema and sample always give the same inputs, so a proof can
be replayed exactly.
"""

from __future__ import annotations

import math
import random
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


def _repeated_key_table(cols: list, pools: dict, key: str | None = None) -> Table:
    """One column is a key repeated across rows with different other values."""
    key = key or cols[0]
    out = []
    for key_value in pools[key][:3]:
        for j in range(3):
            row = []
            for c in cols:
                pool = pools[c]
                row.append(key_value if c == key else pool[(j + 1) % len(pool)])
            out.append(tuple(row))
    return Table(cols, out)
