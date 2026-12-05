"""Targeted input generation: the edge cases a sample of real rows usually lacks.

Given a schema (column -> kind from adapter.KINDS) and an optional sample table, it
returns small deterministic tables that contain nulls, duplicates, boundary values,
empty strings, zero, negative values, timezone-aware timestamps, and an empty table.
Deterministic: the same schema and sample always give the same inputs, so a proof can
be replayed exactly.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from .adapter import KINDS, Table

_VALUES = {
    "int": [None, 0, 1, -1, 2**31 - 1, -(2**31), 7, 7],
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


def _column_pool(kind: str, sample_values: list) -> list:
    if kind not in KINDS:
        raise ValueError(f"unknown kind {kind!r}; expected one of {', '.join(KINDS)}")
    pool = list(_VALUES[kind])
    for v in sample_values:
        if v not in pool:
            pool.append(v)
    return pool


def generate_inputs(schema: dict, sample: Table | None = None, n: int = 3) -> list[Table]:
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
    pools = {c: _column_pool(schema[c], sample_cols[c]) for c in cols}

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
    return tables
