"""Changes listed in the database release notes, and rows built to show them.

Random rows rarely hold the one value that behaves differently on the new version. `upgrade_changes/<engine>.tsv`
lists documented changes: what in a script touches each one and the values that show it. For the changes a script
touches, those values are put into the columns it reads there, on top of rows that already gave output.
"""
from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass
from pathlib import Path

_FOLDER = Path(__file__).parent / "upgrade_changes"
MAX_INPUTS = 300                                # extra inputs for one script
_COMMENT = re.compile(r"--[^\n]*|/\*.*?\*/", re.S)
_LITERAL = re.compile(r"'(?:[^']|'')*'")


@dataclass(frozen=True)
class Change:
    id: str
    version: tuple[int, ...]
    trigger: re.Pattern
    family: str
    values: tuple
    what: str
    url: str


def version_tuple(text: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", text.split("-")[0])[:3])


def load(engine: str) -> list[Change]:
    with open(_FOLDER / f"{engine}.tsv", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))
    return [Change(r["id"], version_tuple(r["changed_in"]), re.compile(r["trigger"]), r["column_type_family"],
                   tuple(v for v in json.loads(r["witness_values"] or "[]") if v is not None), r["description"],
                   r["source_url"]) for r in rows]


def documents(script: str) -> list[str]:
    """JSON texts holding the keys the script's paths read, with the kinds of value versions treat differently."""
    keys = list(dict.fromkeys(re.findall(r"'\$\.\"?(\w+)", script)))[:3]
    if not keys:
        return []
    out = []
    for first, second in (("false", "true"), ("true", "false"), ("null", "1"), ("0", "null"), ('"a"', '"b"'), ('""', "1")):
        out.append("{" + ", ".join(f'"{k}": {first}' for k in keys) + "}")
        out.append("{" + ", ".join(f'"{k}": {first}, "{k}": {second}' for k in keys) + "}")      # a key twice
    return out


def family(kind: str) -> str:
    """The value family of a column type as either server spells it."""
    base = kind.lower().split("(")[0].strip()
    if base.endswith("[]"):
        return "other"
    if "char" in base or "text" in base or base in ("enum", "set"):
        return "text"
    if "int" in base.split(" ")[0] and base != "interval":
        return "integer"
    if base.split(" ")[0] in ("double", "float", "real"):
        return "float"
    if base.split(" ")[0] in ("numeric", "decimal"):
        return "numeric"
    if base == "date":
        return "date"
    if base.startswith(("timestamp", "datetime")):
        return "timestamp"
    if base.startswith("json"):
        return "json"
    return base


def _around(script: str, match: re.Match) -> str:
    """The part of the script a matched construct reads: its brackets, or a short stretch on both sides."""
    start = max(0, match.start() - 80)
    opened = script.find("(", match.start(), match.end() + 2)
    if opened < 0:
        return script[start:match.end() + 80]
    depth = 0
    for at in range(opened, len(script)):
        depth += {"(": 1, ")": -1}.get(script[at], 0)
        if not depth:
            return script[match.start():at + 1]
    return script[match.start():]


def touched(changes: list[Change], script: str, tables: dict, keys: dict, before: tuple, after: tuple) -> list:
    """[(change, columns, read)] for each change between the two versions that the script has a construct for.
    `columns` are (table, position) pairs to put values in; `read` says the construct itself names them."""
    plain = _COMMENT.sub(" ", script)
    blanked = _LITERAL.sub("''", plain)
    free = [(t, i, c[0].lower(), family(c[1])) for t, cols in tables.items() for i, c in enumerate(cols)
            if not any(i in key for key in keys.get(t, []))]
    out = []
    paths = documents(plain)
    if paths:                                   # not a listed change: the generator only lacks the documents
        used = {w.lower() for w in re.findall(r"\w+", blanked)}
        columns = [(t, i) for t, i, name, kind in free if kind in ("json", "text") and name in used]
        out.append((Change("json-paths", after, re.compile(r"\$\."), "none", tuple(paths), "", ""), columns, True))
    for change in changes:
        if not before < change.version <= after:
            continue
        text = plain if "'" in change.trigger.pattern else blanked
        match = change.trigger.search(text)
        if not match:
            continue
        fits = [c for c in free if change.family in ("any", "none") or c[3] == change.family]
        words = {w.lower() for w in re.findall(r"\w+", " ".join(_around(text, m) for m in change.trigger.finditer(text)))}
        named = [c for c in fits if c[2] in words]
        used = {w.lower() for w in re.findall(r"\w+", blanked)}
        columns = named or [c for c in fits if c[2] in used]
        out.append((change, [(t, i) for t, i, _, _ in columns], bool(named)))
    # the changes whose construct names a column come first, so the limit on inputs cuts the vaguer ones
    return sorted(out, key=lambda item: not item[2])


def inputs(found: list, tables: dict, bases: list):
    """(change, note, data): rows that gave output, with one listed value (or all of them in turn) in one column."""
    done, count = set(), 0
    for change, columns, _ in found:
        for table, at in columns:
            column = tables[table][at]
            values = [v for v in change.values if not (column[3] and column[3] > 0 and isinstance(v, str)
                                                       and len(v) > column[3])
                      and not (isinstance(v, str) and v[:1] in "([<{" and re.search(r"(?i)\b(nan|inf)", v)
                               and change.family not in ("json", "xml", "text"))]   # odd coordinates: noise, not data
            for base in bases:
                rows = base.get(table) or []
                if not rows:
                    continue
                choices = [(None, values)] if len(values) > 1 else []
                for value, cycle in choices + [(v, [v]) for v in values]:
                    spread = len(rows) if value is None else min(len(rows), 3)
                    new = [tuple(cycle[n % len(cycle)] if i == at and n < spread else cell for i, cell in enumerate(row))
                           for n, row in enumerate(rows)]
                    key = (table, at, len(rows), repr(cycle))
                    if key in done:
                        continue
                    done.add(key)
                    count += 1
                    if count > MAX_INPUTS:
                        return
                    kind = "JSON documents" if change.id == "json-paths" else "release-note values"
                    note = (f"{kind} in {table}.{column[0]}" if value is None
                            else f"with {value!r} in {table}.{column[0]}")
                    yield change, note, {**base, table: new}


def listed(found: list) -> list[dict]:
    """The changes worth telling the reader about when no rows showed a difference."""
    return [{"id": c.id, "version": ".".join(map(str, c.version)), "description": c.what, "source": c.url}
            for c, columns, read in found if read and c.values and c.family not in ("any", "none")]
