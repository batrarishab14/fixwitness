"""`string_agg`, `array_agg` and the like with no ORDER BY give their values in an order SQL leaves to the engine, so
two versions of a model can list the same values differently. `sort_lists` gives each such call an ORDER BY on its
own argument. It is used only to re-run a difference that was already found: when it goes away, the check says the
two versions differ in list order only. It never turns a difference into a PASS."""
from __future__ import annotations

import re

_CALL = re.compile(r"(?<![\w.\"])(?:string_agg|group_concat|listagg|array_agg|list)\s*\(", re.I)
_HIDDEN = re.compile(r"'(?:[^']|'')*'|\"(?:[^\"]|\"\")*\"|--[^\n]*|/\*.*?\*/", re.S)
_ORDER = re.compile(r"\border\s+by\b", re.I)


def sort_lists(sql: str) -> str:
    # strings, quoted names and comments blanked out (same length), so their brackets and words do not count
    bare = _HIDDEN.sub(lambda m: "_" * len(m.group(0)), sql)
    inserts: list[tuple[int, str]] = []
    for call in _CALL.finditer(bare):
        depth, i, first_end, ordered = 1, call.end(), None, False
        while i < len(bare) and depth:
            ch = bare[i]
            depth += (ch in "([{") - (ch in ")]}")
            if depth == 1 and ch == "," and first_end is None:
                first_end = i
            if depth == 1 and ch in "oO" and _ORDER.match(bare, i):
                ordered = True
            i += 1
        close = i - 1
        if depth or ordered or re.match(r"\s*(over|within)\b", bare[i:], re.I):
            continue
        key = sql[call.end(): first_end if first_end is not None else close]
        key = re.sub(r"^\s*distinct\b", "", key, flags=re.I).strip()
        if key and key != "*" and "--" not in key:
            inserts.append((close, f" order by {key}"))
    for at, text in sorted(inserts, reverse=True):
        sql = sql[:at] + text + sql[at:]
    return sql
