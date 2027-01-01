"""Rows built from the column types and the script's own literals, for values random rows do not hold."""
from __future__ import annotations

import datetime as dt
import re
import struct
import unicodedata
from decimal import Decimal

from fixwitness import engineverify as ev
from fixwitness import upgradehints

MAX_INPUTS = 150                # separate from the cap on listed values, so neither starves the other
GROUP = 8
GEOMETRY = ("point", "linestring", "polygon", "geometry", "multipoint")
_ACCENTS = {"e": "é", "i": "ï", "a": "á", "o": "ö", "u": "ü", "n": "ñ", "c": "ç", "е": "ё", "и": "й"}
# in pairs, so that the two of a pair land in one group
_TEXTS = ("a", "A", "e", "é", "a ", "a", " a", "a\t", "е", "ё", "i", "ï", "ss", "ß", "fi", "ﬁ", "😀", "🚀",
          "1", "01", "1.0", " 1", "a\nb", "a b", "", "2024-02-29", "2038-01-20 00:00:00", "1e3",
          '{"a": 1, "a": 2}', '{"a": 1.0}', '{"a": true}', '{"a": "true"}')


def family(kind: str) -> str:
    base = kind.lower().split("(")[0].strip()
    if base in GEOMETRY:
        return "geometry"
    if "binary" in base or "blob" in base or base == "bytea":
        return "binary"
    if base in ("year", "time", "bit", "boolean", "enum", "set", "interval", "xml") or base.endswith("[]"):
        return "other"
    return upgradehints.family(kind)


def srid(text: str) -> int:
    found = re.search(r"(?i)\bsrid\s+(\d+)|\bst_\w+\s*\(\s*'[^']*'\s*,\s*(\d+)\s*\)", text)
    return int(found.group(1) or found.group(2)) if found else 0


def centres(text: str) -> list[tuple[float, float]]:
    """Coordinates written in the script, in both orders."""
    pairs = re.findall(r"(?i)\bpoint\s*\(?\s*\(?\s*(-?\d+(?:\.\d+)?)\s*[ ,]\s*(-?\d+(?:\.\d+)?)", text)
    out = [(float(a), float(b)) for a, b in pairs[:2]]
    return list(dict.fromkeys(out + [(b, a) for a, b in out])) or [(1.0, 2.0)]


def _points(text: str) -> list[tuple[float, float]]:
    geographic = srid(text) != 0
    out = []
    for x, y in centres(text):
        for dx, dy in ((0, 0), (0.05, -0.2), (1, 0), (0, 1.4), (3, 3), (-40, 10)):
            a, b = x + dx, y + dy
            if not geographic or (-180 <= a <= 180 and -90 <= b <= 90):
                out.append((a, b))
    return list(dict.fromkeys(out))


def wkb(kind: str, points: list, ref: int) -> bytes:
    """A value in the bytes MySQL stores: the SRID, then well-known binary."""
    head = struct.pack("<IB", ref, 1)
    flat = b"".join(struct.pack("<dd", x, y) for x, y in points)
    base = kind.lower().split("(")[0]
    if base == "linestring":
        return head + struct.pack("<II", 2, len(points)) + flat
    if base == "polygon":
        return head + struct.pack("<III", 3, 1, len(points)) + flat
    if base == "multipoint":
        return head + struct.pack("<II", 4, len(points)) + b"".join(
            struct.pack("<BIdd", 1, 1, x, y) for x, y in points)
    return head + struct.pack("<Idd", 1, *points[0])


def geometry(kind: str, text: str, dialect: str, n: int):
    """The nth geometry value of a column, around the coordinates the script writes."""
    points = _points(text)
    x, y = points[n % len(points)]
    if dialect != "mysql":
        return f"({x},{y})"
    side = 0.5
    shape = {"linestring": [(x, y), (x + side, y + side)],
             "polygon": [(x, y), (x + side, y), (x + side, y + side), (x, y)],
             "multipoint": [(x, y), (x + side, y + side)]}.get(kind.lower().split("(")[0], [(x, y)])
    return wkb(kind, shape, srid(text))


def literals(script: str) -> tuple[list[str], list[Decimal]]:
    """The script's literals that can be data: not paths, formats or patterns."""
    texts = [s.replace("''", "'") for s in re.findall(r"'((?:[^']|''){1,60})'", script)]
    texts = [s.strip("%") for s in texts if not re.search(r"^\$|%[a-zA-Z]|[\[\]\\^*+?|{}]|^(YYYY|MM|DD|HH)", s)]
    bare = re.sub(r"'(?:[^']|'')*'", "''", script)
    numbers = [Decimal(n) for n in re.findall(r"(?<![\w.])-?\d{1,12}(?:\.\d+)?(?![\w.])", bare)]
    return list(dict.fromkeys(t for t in texts if t))[:6], list(dict.fromkeys(numbers))[:6]


def variants(text: str) -> list[str]:
    """Forms of one literal that a comparison, a search or a pattern may treat differently."""
    accented = next((text[:i] + _ACCENTS[c] + text[i + 1:] for i, c in enumerate(text.lower()) if c in _ACCENTS), text)
    plain = "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))
    return list(dict.fromkeys([text, text.upper(), text.lower(), text + " ", accented, plain, f"x {text} y {text} z",
                               f"{text} {text}", text + "s", f"{text}-1", f"1 {accented}"]))


_SEARCH = r"(?i)\b(?:to_tsvector|ts_headline|ts_rank\w*)\s*\("
_FROM_WKT = r"(?i)\bst_\w*(?:fromtext|fromwkt)\s*\(\s*(?:\w+\.)?{column}\b"


def well_known_texts(script: str) -> list[str]:
    """Geometry as text, for a column the script parses."""
    out = []
    for x, y in _points(script)[:6]:
        out += [f"POINT({x} {y})", f"LINESTRING({x} {y},{x + 1} {y + 1})"]
    return out


def parsed_as_geometry(script: str, column: str) -> bool:
    return bool(re.search(_FROM_WKT.format(column=re.escape(column)), script))


def documents(script: str) -> list[str]:
    """Long texts holding the words a full-text query searches for, apart and side by side."""
    words = [w for text in re.findall(r"(?i)to_tsquery\s*\(\s*(?:'[^']*'\s*,\s*)?'((?:[^']|'')*)'", script)
             for w in re.findall(r"[^\W\d_]{3,}", text)][:3]
    if not words:
        return []
    filler = " ".join(["we checked the file again and sent a note"] * 4)
    apart = f" {filler} ".join(words)
    together = " ".join(words)
    return [f"{filler} {together} {filler} {apart} {filler} {together}",
            f"{apart} {filler} {together}", f"{filler} {apart} {filler}",
            f"{words[0]} {filler} {together} {filler} {words[-1]}"]


def pool(kind: str, script: str, dialect: str, column: str = "") -> list:
    """The values to try in a column of this type."""
    base, group = kind.lower().split("(")[0].strip(), family(kind)
    texts, numbers = literals(script)
    if group == "geometry":
        return [geometry(kind, script, dialect, n) for n in range(len(_points(script)))]
    if group == "text":
        parsed = well_known_texts(script) if column and parsed_as_geometry(script, column) else []
        long = documents(script) if re.search(_SEARCH, script) else []
        return parsed + long + list(_TEXTS) + [v for t in texts for v in variants(t)]
    if group == "binary":
        words = list(_TEXTS) + [v for t in texts for v in variants(t)]
        return [w.encode() for w in words] + [b"\x00", b"\xff", b"\x00\x00\x00\x01", bytes(range(16))]
    if group in ("integer", "numeric", "float"):
        near = [n + d for n in numbers for d in (0, 1, -1)] + [n * 1000 for n in numbers]
        if group == "integer":
            bits = {"tinyint": 8, "smallint": 16, "mediumint": 24, "bigint": 64}.get(base, 32)
            return [0, -1, 1, 2, 2 ** (bits - 1) - 1, -(2 ** (bits - 1))] + [int(n) for n in near]
        halves = [n + d for n in numbers for d in (Decimal("0.5"), Decimal("-0.5"))]
        fractions = [Decimal(v) for v in ("0", "-1", "0.1", "0.2", "0.3", "2.5", "1.005", "123456789.125")]
        values = fractions + near + halves
        if group == "float":
            values = [float(v) for v in values] + [1e300, 1e-300]
        if dialect == "postgres" and "(" not in kind:
            values += [float("nan"), float("inf"), float("-inf")] if group == "float" else [Decimal("NaN")]
        return values
    if group in ("date", "timestamp"):
        days = [dt.date(1969, 12, 31), dt.date(1970, 1, 1), dt.date(2024, 2, 29), dt.date(2038, 1, 19),
                dt.date(2038, 1, 20), dt.date(2106, 2, 8), dt.date(9999, 12, 31), dt.date(2024, 1, 31)]
        for text in texts:
            try:
                day = dt.date.fromisoformat(text[:10])
                days += [day - dt.timedelta(1), day, day + dt.timedelta(1)]
            except (ValueError, OverflowError):
                pass
        if group == "date":
            return days
        near = []
        # a written time, with or without an offset: the rows that a shift of the clock moves across it
        for text in re.findall(r"'(\d{4}-\d\d-\d\d[ T]\d\d:\d\d(?::\d\d)?)", script):
            try:
                written = dt.datetime.fromisoformat(text)
            except ValueError:
                continue
            near += [written + dt.timedelta(hours=h) for h in (0, -1, 1, -3, 3, -5, 5, -6, 6, -12, 12)]
        return near + [dt.datetime.combine(d, t) for d in days for t in (dt.time(), dt.time(23, 59, 59))]
    if group == "json":
        keys = list(dict.fromkeys(re.findall(r"\$\.\"?(\w+)", script)))[:3] or ["a"]
        return ["{" + ", ".join(f'"{k}": {v}' for k in keys) + "}" for v in
                ("1", "1.0", "0.1234567890123456789", "true", '"true"', "null", '"a"', '"A"', "[1, 2]", "{}", "1e3")]
    if base == "interval":
        halves = [f"00:{m:02d}:30" for m in (0, 1, 2, 3)]          # ties for rounding to whole minutes
        return halves + ["-00:02:30", "00:00:00.5", "90 seconds", "36 hours", "1.5 days", "30 days", "1 month",
                         "1 year", "1 year 2 months 3 days 04:05:06.7", "-1 month 1 day"] + [
                             t for t in texts if re.search(r"(?i)\d\s*(sec|min|hour|day|week|mon|year)", t)]
    if base == "year":
        return [1901, 1970, 2000, 2038, 2155]
    if base == "time":
        return [dt.time(), dt.time(12, 30), dt.time(23, 59, 59)]
    return []


def derived(script: str, tables: dict, keys: dict, bases: list, dialect: str, pool=None):
    """(note, data): one column, with the columns it is joined to, holding a group of its type's values."""
    used = {w.lower() for w in re.findall(r"\w+", script)}
    joined = ev.column_hints(script)[1]
    done, count = set(), 0
    for base in bases:
        for table, columns in tables.items():
            for at, column in enumerate(columns):
                name, kind, _, length = column
                group = joined.get(name.lower(), name.lower())
                if name.lower() not in used or not base.get(table) or (table, at) in done:
                    continue
                values = (pool or globals()["pool"])(kind, script, dialect, name)
                if length and length > 0 and family(kind) in ("text", "binary"):
                    values = list(dict.fromkeys(v[:length] for v in values))
                places = [(t, i) for t, cols in tables.items() for i, c in enumerate(cols)
                          if joined.get(c[0].lower(), c[0].lower()) == group and family(c[1]) == family(kind)]
                places = places if name.lower() in joined else [(table, at)]
                done.update(places)
                for start in range(0, len(values), GROUP):
                    chunk = values[start:start + GROUP]
                    if count >= MAX_INPUTS:
                        return
                    count += 1
                    yield f"edge values in {table}.{name}", _filled(base, tables, keys, places, chunk)


def _filled(base: dict, tables: dict, keys: dict, places: list, chunk: list) -> dict:
    data = dict(base)
    for table in dict.fromkeys(t for t, _ in places):
        rows = base.get(table) or [tuple(None for _ in tables[table])]
        changed = {i for t, i in places if t == table}
        unique = {key[0] for key in keys.get(table, []) if len(key) == 1}
        new = []
        for n, value in enumerate(chunk):
            row = list(rows[n % len(rows)])
            for i, column in enumerate(tables[table]):
                if i in unique and i not in changed and family(column[1]) == "integer":
                    row[i] = n + 1
                if i in changed:
                    row[i] = value
            new.append(tuple(row))
        data[table] = new
    return data


def folded(result) -> str:
    """A result with case, accents and trailing spaces removed: values a MySQL collation treats as ties."""
    text = unicodedata.normalize("NFD", repr(result))
    text = "".join(c for c in text if not unicodedata.combining(c)).casefold()
    return re.sub(r"\s+(?=['\"])", "", text)
