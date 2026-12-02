"""Which edge cases does the user's own data already contain?

A generated input that differs between the original and the change is a FAIL when the data already
shows that kind of input (a NULL exists in that column, that key is repeated, a case variant of that
text exists ...). When the data does not contain it today, the difference is a REVIEW: the two versions
agree on every shape the data has, and differ only where it has never been.

Only seven kinds of generated input can be "not in the data"; everything else (the sample itself, number
and date formats, odd characters, schema changes ...) stays a FAIL.
"""

from __future__ import annotations

import csv
import io

from fixwitness.cases import is_numeric

ELIGIBLE = ("empty", "null-column", "duplicate", "duplicate-row", "pairs", "case", "whitespace")


def _parse(data: bytes | None) -> tuple[list[str], list[list[str]]] | None:
    if not data:
        return None
    try:
        rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig"), newline="")))
    except (UnicodeDecodeError, csv.Error):
        return None
    if not rows:
        return None
    header = rows[0]
    return header, [r + [""] * (len(header) - len(r)) for r in rows[1:]]


def _column(table: tuple[list[str], list[list[str]]], name: str) -> list[str] | None:
    header, rows = table
    if name not in header:
        return None
    i = header.index(name)
    return [r[i] for r in rows]


def unseen_edge(category: str, column: str | None, value: str | None,
                tables: dict[str, bytes] | None, sample: bytes | None) -> str | None:
    """A sentence naming the edge case this generated input has and the data lacks, or None when the data
    already shows it (or the kind of input is not one that can be absent)."""
    if category not in ELIGIBLE or not column:
        return None
    if tables is not None:
        table_name, _, col = column.partition(".")
        parsed = _parse(tables.get(table_name))
        where = f"{table_name}.{col}"
        if not col:
            col, where = "", table_name
    else:
        parsed, col, where = _parse(sample), column, column
    if parsed is None:
        return None
    header, rows = parsed
    if not rows:
        return None
    if category == "duplicate-row":
        seen = {tuple(r) for r in rows}
        return None if len(seen) < len(rows) else "a row that appears twice"
    if col not in header:
        return None
    values = _column(parsed, col) or []
    nonblank = [v for v in values if v.strip()]
    if category in ("empty", "null-column"):
        return None if len(nonblank) < len(values) else f"a NULL or empty value in {where}"
    if category == "duplicate":
        return None if len(set(nonblank)) < len(nonblank) else f"a repeated value in {where}"
    if category == "whitespace":
        return None if any(v != v.strip() for v in values) else f"padded text in {where}"
    if category == "case":
        groups: dict[str, set[str]] = {}
        for v in nonblank:
            groups.setdefault(v.lower(), set()).add(v)
        return None if any(len(g) > 1 for g in groups.values()) else f"the same text in different case in {where}"
    if category == "pairs":
        if value and all(is_numeric([p.strip()]) for p in value.split(" | ")):
            return None  # two numbers: a precision edge, not a repeated key
        cols = list(zip(*rows))
        if not any(len(set(c)) == len(c) and all(v.strip() for v in c) for c in cols) or len(rows) < 2:
            return None  # no column is a key in the data, so repeating a row repeats nothing new
        return f"two rows with the same key and different {where}"
    return None
