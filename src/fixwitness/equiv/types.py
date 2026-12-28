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
import re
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
    if isinstance(x, (int, Decimal)) and isinstance(y, (int, Decimal)) and not isinstance(x, bool) and not isinstance(y, bool):
        return x == y   # both exact: a tolerance would hide 2147483647 against 2147483646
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


def _zero_key(c):
    # -0.0 and 0.0 (and Decimal zeros of any sign or scale) are the same cell: give them one sort key, so an unordered
    # compare pairs the rows that hold them (repr(-0.0) is "-0.0")
    if isinstance(c, (float, Decimal)) and not isinstance(c, bool):
        try:
            if c == 0:
                return 0.0
        except Exception:
            pass
    return c


def _sort_key(row):
    # Every NULL spelling (None, NaN, NaT, Decimal NaN) gets the same key: cells_equal treats them as equal, so an unordered
    # compare must pair them too. Keyed apart (None -> "" but NaN -> "nan"), a pandas upgrade that turns None into NaN
    # sorted the two sides differently and compared the wrong rows.
    # A float is keyed to 9 digits: 199.99999999999997 and 200.0 are equal to cells_equal, but their full text sorts
    # them far apart ("199..." before "20.0"), which paired the wrong rows.
    def key(c):
        v = _zero_key(c)
        return float(f"{v:.9g}") if isinstance(v, float) else v

    return tuple(("" if normalize_cell(c) is None else repr(key(c))) for c in row)


def compare_tables(before: Table, after: Table, ordered: bool = False, limit: int = 20, columns_by_name: bool = False) -> list[Difference]:
    """Compare two tables under the shared rules. Empty list means equivalent."""
    if after.columns == ["__error__"] and before.columns == ["__error__"]:
        # both versions raised on this input: there is no output to differ, and an exception's type or wording is not data
        return []
    if after.columns == ["__error__"] and before.columns != ["__error__"]:
        # the new code raised where the old one ran: a behaviour change, reported as an error, not as a column rename
        return [Difference("error", f"new code raises an error: {after.rows[0][0] if after.rows else 'unknown error'}")]
    order: list[int] | None = None
    if columns_by_name:
        b_low = [c.lower() for c in before.columns]
        a_low = [c.lower() for c in after.columns]
        if len(set(b_low)) != len(b_low) or len(set(a_low)) != len(a_low):
            return [Difference("columns", f"output column names changed: duplicate columns ({before.columns} -> {after.columns})")]
        b_set, a_set = set(b_low), set(a_low)
        if b_set != a_set:
            removed = [c for c in before.columns if c.lower() not in a_set]
            added = [c for c in after.columns if c.lower() not in b_set]
            parts = ([f"removed {removed}"] if removed else []) + ([f"added {added}"] if added else [])
            return [Difference("columns", f"output column names changed: {', '.join(parts)}")]
        idx_by_name = {c.lower(): idx for idx, c in enumerate(after.columns)}
        order = [idx_by_name[c.lower()] for c in before.columns]
    elif before.columns != after.columns:
        return [Difference("columns", f"output column names changed: {before.columns} -> {after.columns}")]
    if len(before.rows) != len(after.rows):
        return [Difference("row_count", f"{len(before.rows)} rows vs {len(after.rows)} rows")]
    rows_b, rows_a = list(before.rows), list(after.rows)
    if order is not None:
        rows_a = [tuple(r[k] for k in order) for r in rows_a]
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
    if not out:
        return _dtype_differences(before, after, rows_b, rows_a, order) or _part_differences(before, after)
    return out


def _part_differences(before: Table, after: Table) -> list[Difference]:
    """The rest of what the two calls did (values inside a returned container, changed argument frames), in order."""
    pb, pa = dict(before.parts or ()), dict(after.parts or ())
    for label in list(pb) + [x for x in pa if x not in pb]:
        if label not in pa or label not in pb:
            side = "old" if label in pb else "new"
            what = f"only the {side} code changes {label.split(' after the call')[0]}" if "argument " in label \
                else f"only the {side} code returns {label}"
            return [Difference("part", what)]
        found = compare_tables(pb[label], pa[label], ordered=True, limit=1)
        if found:
            d = found[0]
            where = f", column {d.column}" if d.column else ""
            values = f": {d.before!r} -> {d.after!r}" if d.kind in ("cell", "dtype") else ""
            return [Difference("part", f"{label}{where}: {d.detail}{values}")]
    return []


def _dtype_class(name: str) -> str:
    if "|" in str(name):
        return "|".join(_dtype_class(x) for x in str(name).split("|"))
    if str(name).startswith("category ordered"):
        return str(name)   # the category values are case-sensitive
    n = str(name).lower()
    if n.startswith("datetime64"):
        zone = n.split(",", 1)[1].strip(" ]") if "," in n else ""   # the zone decides the local date and hour
        fixed = re.fullmatch(r"pytz\.fixedoffset\((-?\d+)\)", zone)   # pandas 2 and 3 spell a fixed offset differently
        if fixed:
            minutes = int(fixed.group(1))
            zone = f"utc{'-' if minutes < 0 else '+'}{abs(minutes) // 60:02d}:{abs(minutes) % 60:02d}"
        return "datetime64" + (f",tz={zone}" if zone else "")   # the unit (ns, us) changes between pandas versions: not a type change
    return {"object": "text", "str": "text", "string": "text", "string[python]": "text", "string[pyarrow]": "text"}.get(n, n)


def _is_null(v) -> bool:
    return v is None or (isinstance(v, float) and v != v)


def _dtype_differences(before: Table, after: Table, rows_b, rows_a, order) -> list[Difference]:
    """Same values, but a column's dtype changed (int64 -> uint32, int -> float): a downstream join key, a parquet schema or an
    integer division can break on it. Only for two tables of the same stack that report dtypes; empty and all-NULL columns are
    skipped (their dtype is whatever the library defaults to)."""
    db, da = before.dtypes, after.dtypes
    if not db or not da or db[0] != da[0] or not rows_b:
        return []
    tb, ta = list(db[1]), list(da[1])
    if order is not None:
        ta = [ta[k] for k in order]
    if len(tb) != len(before.columns) or len(ta) != len(tb):
        return []
    for j, (x, y) in enumerate(zip(tb, ta)):
        if _dtype_class(x) == _dtype_class(y):
            continue
        if all(_is_null(r[j]) for r in rows_b) and all(_is_null(r[j]) for r in rows_a):
            continue   # all-NULL on both sides (None or NaN): the dtype is the library's default for "nothing"
        xs, ys = str(x).split("|"), str(y).split("|")
        k = next((i for i, (p, q) in enumerate(zip(xs, ys)) if _dtype_class(p) != _dtype_class(q)), 0)
        x, y = xs[k], ys[min(k, len(ys) - 1)]
        return [Difference("dtype", f"column dtype changes {x} -> {y} (values are equal)", None, before.columns[j], x, y)]
    return []
