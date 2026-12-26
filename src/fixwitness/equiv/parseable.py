"""Columns of text a parser can read, in several spellings, for code that parses text.

An edit to a parser usually accepts or rejects one more spelling: spaces around a number, a `Z` or `+01` offset. A column
of random strings only makes both versions fail, so each spelling gets a column of its own."""

from __future__ import annotations

import inspect
import re

from .adapter import Table

_TO_NUMBER = re.compile(r"cast\(\s*(?:pl\.)?(?:Float|Int)|to_numeric|astype\(\s*[\"']?(?:np\.)?(?:float|int)")
_TO_TIME = re.compile(r"to_datetime|to_date\b|strptime")
NUMBERS = [["1", " 2.5 ", "-3 "], ["\t4\n", " 5", "6 "], ["1", "2.5", "1e3"]]
TIMES = [[f"2024-01-0{d}T10:00:00{zone}" for d in (1, 2, 3)] for zone in ("Z", "+01", "+01:00", "+0100", "")] + [
    ["2024-01-01", "2024-02-29", "2024-12-31"], ["2024-01-01 10:00:00", "2024-02-29 23:59:59", "2024-12-31 00:00:00"]]
_FORMAT_PARAMS = ("format", "fmt", "date_format", "datetime_format")


def tables(schema: dict, *functions) -> list[Table]:
    text = [c for c, k in schema.items() if k == "str"]
    if not text:
        return []
    source = ""
    for fn in functions:
        try:
            source += inspect.getsource(fn)
        except (OSError, TypeError):
            pass
    spellings = (NUMBERS if _TO_NUMBER.search(source) else []) + (TIMES if _TO_TIME.search(source) else [])
    cols = list(schema)
    return [Table(cols, [tuple(values[i] if c in text else None for c in cols) for i in range(len(values))])
            for values in spellings]


def is_format_param(name: str) -> bool:
    return name in _FORMAT_PARAMS


def format_of(frames: list) -> str:
    """The strptime format of the first text value in the input, as a caller of the function would pass it."""
    for frame in frames:
        columns = getattr(frame, "columns", None)
        series = [frame[c] for c in columns] if columns is not None else [frame]
        for column in series:
            try:
                value = next((v for v in column.to_list() if isinstance(v, str)), None)
            except AttributeError:
                continue
            match = value and re.match(r"\d{4}-\d\d-\d\d(?:([T ])\d\d:\d\d:\d\d(.*))?$", value)
            if match:
                if not match.group(1):
                    return "%Y-%m-%d"
                return f"%Y-%m-%d{match.group(1)}%H:%M:%S" + ("%z" if match.group(2) else "")
    return "%Y-%m-%d"
