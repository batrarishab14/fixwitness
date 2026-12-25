"""What a call can be seen to do, and inputs that let a change show.

A PASS is only worth something when the comparison looked at everything the function did, on inputs that could
tell the two versions apart. This module adds the parts the plain "compare the return value" path missed:

* values inside a returned tuple, list, dict or dataclass (their printed form rounds floats and hides dtypes);
* changes the function makes to the frames it was given (in-place edits, a dropped ``.copy()``);
* tables long enough to cross a size written in the code (``rolling(30)``, ``head(50)``);
* text columns that parse as numbers or dates, so code that parses them runs at all.
"""

from __future__ import annotations

import dataclasses
import random
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from .adapter import Table

_MAX_DEPTH = 4
_MAX_PARTS = 200
_MIN_SIZE, _MAX_SIZE = 8, 1000


def _is_data(v) -> bool:
    """A frame, series, index or array: something whose printed form is not its value."""
    module = type(v).__module__.split(".")[0]
    if module in ("pandas", "polars"):
        return type(v).__name__ in ("DataFrame", "Series", "LazyFrame") or hasattr(v, "dtype")
    return module == "numpy" and getattr(v, "ndim", 0) > 0


def _items(v):
    if isinstance(v, dict):
        return [(f"[{k!r}]", x) for k, x in v.items()]
    if isinstance(v, (list, tuple)):
        return [(f"[{i}]", x) for i, x in enumerate(v)]
    if dataclasses.is_dataclass(v) and not isinstance(v, type):
        return [(f".{f.name}", getattr(v, f.name)) for f in dataclasses.fields(v)]
    return None


def _holds_data(v, depth: int = 0) -> bool:
    if _is_data(v):
        return True
    items = _items(v)
    return items is not None and depth < _MAX_DEPTH and any(_holds_data(x, depth + 1) for _, x in items)


def result_parts(result, to_table) -> tuple | None:
    """(label, Table) for every value inside a returned container that holds a frame, series or array.
    None for anything else, so plain return values compare as before."""
    if _items(result) is None or not _holds_data(result):
        return None
    out: list = []

    def walk(v, label, depth):
        if len(out) >= _MAX_PARTS:
            return
        items = None if _is_data(v) else _items(v)
        if items is not None and depth < _MAX_DEPTH:
            out.append((f"{label} kind", Table(["value"], [(f"{type(v).__name__} of {len(items)}",)])))
            for sub, x in items:
                walk(x, label + sub, depth + 1)
            return
        out.append((label, to_table(v)))

    walk(result, "returned", 0)
    return tuple(out)


def snapshot(kwargs: dict) -> dict:
    """A private copy of every frame or series argument, taken before the call."""
    out = {}
    for name, v in kwargs.items():
        module = type(v).__module__.split(".")[0]
        if module == "pandas" and hasattr(v, "copy"):
            out[name] = v.copy(deep=True)
        elif module == "polars" and hasattr(v, "clone"):
            out[name] = v.clone()
    return out


def _changed(before, after) -> bool:
    try:
        if type(before).__module__.split(".")[0] == "polars":
            if hasattr(before, "schema"):
                return before.schema != after.schema or not before.equals(after)
            return before.dtype != after.dtype or before.name != after.name or not before.equals(after)
        if hasattr(before, "columns"):
            if list(before.columns) != list(after.columns) or list(before.dtypes) != list(after.dtypes):
                return True
        elif before.dtype != after.dtype or before.name != after.name:
            return True
        return list(before.index.names) != list(after.index.names) or not before.index.equals(after.index) \
            or not before.equals(after)
    except Exception:
        return True


def argument_parts(kwargs: dict, snaps: dict, to_table) -> tuple:
    """(label, Table) for every argument frame the call changed. A side that changes nothing has none."""
    return tuple((f"argument {name} after the call", to_table(kwargs[name]))
                 for name, was in snaps.items() if _changed(was, kwargs[name]))


def with_parts(table: Table, result, kwargs: dict, snaps: dict, to_table) -> Table:
    parts = (result_parts(result, to_table) or ()) + argument_parts(kwargs, snaps, to_table)
    if parts:
        table.parts = parts
    return table


def _sizes(literals) -> list[int]:
    return sorted({int(v) for v in literals
                   if isinstance(v, int) and not isinstance(v, bool) and _MIN_SIZE <= v <= _MAX_SIZE})


def _cell(kind: str, i: int, rank: int, text: str):
    if kind == "int":
        return rank
    if kind == "float":
        return rank + 0.5
    if kind == "str":
        return text
    if kind == "bool":
        return rank % 2 == 0
    if kind == "date":
        return date(2024, 1, 1) + timedelta(days=i)
    if kind == "timestamp":
        return datetime(2024, 1, 1, tzinfo=timezone.utc) + timedelta(hours=i)
    if kind == "decimal":
        return Decimal(rank)
    return None


def size_tables(schema: dict, literals) -> list[Table]:
    """Two long tables, a few rows past the largest size the code mentions: one with a distinct key per row,
    one where most rows share a key (so a per-group count can pass the size too)."""
    sizes = _sizes(literals)
    if not sizes or not schema:
        return []
    n = sizes[-1] + 5
    cols = list(schema)
    ranks = list(range(n))
    random.Random(7).shuffle(ranks)
    return [Table(cols, [tuple(_cell(schema[c], i, ranks[i], text(i)) for c in cols) for i in range(n)])
            for text in (lambda i: f"k{i}", lambda i: "g0" if i < n - 3 else "g1")]


_TEXTS = (("1", "2", "10", "3"), ("2024-01-31", "2024-02-29", "2024-12-31", "2025-03-01"))


def parsed_text_tables(schema: dict) -> list[Table]:
    """Tables whose text columns hold numbers, then ISO dates: code that parses a text column crashes on the
    ordinary string pool, which left only the empty or all-NULL inputs to compare."""
    if "str" not in schema.values():
        return []
    cols = list(schema)
    return [Table(cols, [tuple(_cell(schema[c], i, i + 1, texts[i]) for c in cols) for i in range(len(texts))])
            for texts in _TEXTS]


def reach_tables(schema: dict, literals) -> list[Table]:
    return parsed_text_tables(schema) + size_tables(schema, literals)


def has_real_row(tables) -> bool:
    """True when some frame has a row with no NULL in it."""
    for t in tables:
        if t is None:
            continue
        for row in t.rows:
            if all(v is not None and v == v for v in row):
                return True
    return False
