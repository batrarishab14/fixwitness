"""The shared data and type layer: one rule set for comparing values on every stack.

Rules (kept deliberately small and documented):
- NULL: None, NaN and NaT are all NULL. NULL equals NULL, and NULL never equals "".
- Floats: equal when within relative tolerance 1e-9 or absolute 1e-12.
- Decimals: compared by exact value after normalising to a fixed scale.
- Timestamps: timezone-aware values are converted to UTC; naive values stay naive.
  A naive value never equals an aware one (reported as a difference).
- Strings: exact match, no trimming.
- Row order is ignored unless the caller asks for ordered comparison.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation

from .adapter import Table

REL_TOL = 1e-9
ABS_TOL = 1e-12
def normalize_cell(value):
    """Map a raw value to a comparable form. Returns None for NULL."""
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    if type(value).__name__ == "NaTType":  # pandas/numpy NaT, without importing either
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, Decimal):
        if value.is_nan():
            return None
        return value.normalize()
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            return ("aware", value.astimezone(timezone.utc).replace(tzinfo=None))
        return ("naive", value)
    if isinstance(value, date):
        return value
    if isinstance(value, (int, float, str)):
        return value
    return str(value)


def _as_number(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, Decimal):
        try:
            return float(value)
        except (InvalidOperation, ValueError):
            return None
    return None


def cells_equal(a, b) -> bool:
    """Equality under the shared rules. Inputs are raw cells, not normalised."""
    x, y = normalize_cell(a), normalize_cell(b)
    if x is None or y is None:
        return x is None and y is None
    if isinstance(x, tuple) or isinstance(y, tuple):
        return x == y
    nx, ny = _as_number(x), _as_number(y)
    if nx is not None and ny is not None:
        if math.isinf(nx) or math.isinf(ny):
            return nx == ny
        return math.isclose(nx, ny, rel_tol=REL_TOL, abs_tol=ABS_TOL)
    # Different kinds never match: the string "1" is not the number 1, and True is not 1.
    return type(x) is type(y) and x == y


def normalize_table(table: Table) -> Table:
    """A copy with every cell normalised. Used for proofs and stable hashing."""
    return Table(list(table.columns), [tuple(normalize_cell(c) for c in row) for row in table.rows])


@dataclass(frozen=True)
class Difference:
    kind: str          # "columns", "row_count", or "cell"
    detail: str
    row: int | None = None
    column: str | None = None
    before: object = None
    after: object = None


def _sort_key(row):
    return tuple(("" if c is None else repr(c)) for c in row)


def compare_tables(before: Table, after: Table, ordered: bool = False, limit: int = 20) -> list[Difference]:
    """Compare two tables under the shared rules. Empty list means equivalent."""
    if after.columns == ["__error__"] and before.columns != ["__error__"]:
        # the new code raised where the old one ran: a behaviour change, reported as an error, not as a column rename
        return [Difference("error", f"new code raises an error: {after.rows[0][0] if after.rows else 'unknown error'}")]
    if before.columns != after.columns:
        return [Difference("columns", f"output column names changed: {before.columns} -> {after.columns}")]
    if len(before.rows) != len(after.rows):
        return [Difference("row_count", f"{len(before.rows)} rows vs {len(after.rows)} rows")]
    rows_b, rows_a = list(before.rows), list(after.rows)
    if not ordered:
        rows_b = sorted(rows_b, key=_sort_key)
        rows_a = sorted(rows_a, key=_sort_key)
    out: list[Difference] = []
    for i, (rb, ra) in enumerate(zip(rows_b, rows_a)):
        for j, (cb, ca) in enumerate(zip(rb, ra)):
            if not cells_equal(cb, ca):
                out.append(Difference("cell", "value differs", i, before.columns[j], cb, ca))
                if len(out) >= limit:
                    return out
    return out
