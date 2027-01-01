"""Changes listed in the database release notes, and rows built to show them.

Random rows rarely hold the one value that behaves differently on the new version. `upgrade_changes/<engine>.tsv`
lists documented changes: what in a script touches each one and the values that show it. For the changes a script
touches, those values are put into the columns it reads there, on top of rows that already gave output.
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import random
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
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
    return out + _shaped_documents(script)[:16]


def _paths(script: str) -> list[tuple]:
    """The steps of each JSON path in the script: names, and "[]" for an array step."""
    found = []
    for literal in _LITERAL.findall(script):
        root: tuple = ()
        for match in re.finditer(r'([$@])((?:\."?\w+"?(?!\w|"|\()|\[[^\]]*\])+)', literal):
            steps = tuple("[]" if step.startswith("[") else step.strip('."')
                          for step in re.findall(r'\."?\w+"?|\[[^\]]*\]', match.group(2)))
            if match.group(1) == "$":
                root = steps
            else:
                steps = root + steps
            found.append(steps)
    paths = list(dict.fromkeys(found))
    return [p for p in paths if not any(q != p and q[:len(p)] == p for q in paths)][:4]


def _nest(paths: list, value):
    """A document holding `value` at the end of every path."""
    if any(not p for p in paths):
        return value
    if any(p[0] == "[]" for p in paths):
        return [_nest([p[1:] for p in paths if p[0] == "[]"], value)]
    return {key: _nest([p[1:] for p in paths if p[0] == key], value) for key in dict.fromkeys(p[0] for p in paths)}


def _shaped_documents(script: str) -> list[str]:
    """Documents shaped like the script's paths, holding the texts it compares with, numbers written with a decimal
    point, and times with a zone around the dates it names."""
    paths = _paths(script)
    if not paths:
        return []
    values: list = [t[1:-1].replace("''", "'") for t in _LITERAL.findall(script) if "$" not in t and len(t) <= 42][:6]
    for text in dict.fromkeys(re.findall(r"\d{4}-\d\d-\d\d", script)):
        try:
            day = dt.date.fromisoformat(text)
        except ValueError:
            continue
        values += [f"{day - dt.timedelta(1)}T10:00:00Z", f"{day + dt.timedelta(1)}T10:00:00Z", f"{day}T00:00:00+02:00"]
    values = values[:11] + [10.0, 1.5, "10", 0, None]
    return [json.dumps(_nest(paths, v)) for v in values]


_DOT = re.compile(r"(\\.|\[(?:\\.|[^\]])*\])|\.(?:[*+?]|\{\d+(?:,\d*)?\})?")


def xml_texts(script: str) -> list[str]:
    """XML documents with CDATA sections and entities in the elements and attributes the script's paths name."""
    from fixwitness.pgupgrade import xml_paths
    tree: dict = {}
    for path in xml_paths(script):
        node = tree
        for step in re.sub(r"\[[^\]]*\]", "", path).split("/"):
            if re.fullmatch(r"@?[A-Za-z_][\w.-]*", step):
                node = node.setdefault(step, {})
    if not tree:
        return []

    def element(tag, children, text):
        attributes = "".join(f' {n[1:]}="a &amp; b"' for n in children if n.startswith("@"))
        inner = "".join(element(t, c, text) for t, c in children.items() if not t.startswith("@")) or text
        return f"<{tag}{attributes}>{inner}</{tag}>"

    tag, children = next(iter(tree.items()))
    return [element(tag, children, text) for text in
            ("<![CDATA[A & B]]>", "<![CDATA[x < y]]>", "R&amp;D &lt;1&gt;", "<![CDATA[plain]]>")]


def line_breaks(script: str) -> list[str]:
    """Texts that match a pattern of the script only if `.` matches a line break."""
    from fixwitness.pgupgrade import _random_match
    out = []
    literal = r"'((?:[^'\\]|''|\\.)*)'"
    for found in re.finditer(rf"(?i)(?:\b(?:regexp|rlike)\s+|\bregexp_\w+\s*\([^,()]*,\s*){literal}", script):
        pattern = found.group(1).replace("''", "'").replace("\\\\", "\\")
        if pattern.endswith("$") and not pattern.endswith("\\$"):   # `$` may or may not match before a last line break
            try:
                text = _random_match(pattern.removeprefix("^").removesuffix("$"), random.Random(pattern))
            except re.error:
                text = None
            if text:
                out.append(text + "\n")
        broken = _DOT.sub(lambda m: m.group(1) or "\n", pattern)
        if broken == pattern:
            continue
        broken = broken.removeprefix("^").removesuffix("$")
        try:
            text = _random_match(broken, random.Random(broken))
        except re.error:
            continue
        if text and "\n" in text:
            out += [text, text.replace("\n", "\r\n")]
    return list(dict.fromkeys(out))


def search_texts(script: str) -> list[str]:
    """Texts holding the words a full-text query looks for, in other word forms, alone and in a longer sentence."""
    words: list = []
    for query in re.findall(r"(?i)\b(?:(?:plain|phrase)to_tsquery|websearch_to_tsquery|to_tsquery)\s*\(\s*(?:'[^']*'\s*,\s*)?'([^']*)'",
                            script):
        words += [w for w in re.findall(r"[^\W\d_]{3,}", query) if w.lower() not in ("and", "not")]
    words = list(dict.fromkeys(words))[:4]
    if not words:
        return []
    out = [word + end for word in words for end in ("", "se", "sen", "e", "en", "es", "s", "er")]
    both = " and ".join(words)
    filler = "we checked the file again and sent a short note about it to the team that day"
    out += [both, f"{filler} {words[0]} {filler} {' '.join(words[1:])} {filler}",
            f"{words[0]}-{words[-1]}, {words[0]}. {filler}; {words[-1]}",
            " ".join([words[0]] * 3 + [filler] + [words[-1]] * 2)]
    return list(dict.fromkeys(out))


def borders(low: str, high: str, count: int) -> list[str]:
    """The values where width_bucket(x, low, high, count) moves to the next bucket, when they are short decimals."""
    try:
        low, high = Decimal(low), Decimal(high)
    except InvalidOperation:
        return []
    out = []
    for k in range(min(count, 20) + 1):
        value = low + (high - low) * k / count
        if value == round(value, 6):
            out.append(format(round(value, 6).normalize(), "f"))
    return out


_POINT = re.compile(r"(?i)\bpoint\s*\(\s*(?:\w+\.)?(\w+)\s*,\s*(?:\w+\.)?(\w+)\s*\)")
# segments that are sloped, and parallel or perpendicular to each other: random coordinates almost never are
_SEGMENTS = ((0, 0, 3, 4), (0, 0, -4, 3), (0, 0, 6, 8), (1, 1, 4, 5), (0, 0, 4, -3), (0, 0, 1, 1), (0, 0, -1, 1),
             (0, 0, 7, 0), (0, 0, 0, 7))


_HASHED = r"(?i)(?:\w+\.)?(\w+)\s*=\s*(sha2|sha1|md5)\s*\(\s*(?:\w+\.)?(\w+)\s*(?:,\s*(\d+)\s*)?\)"


def hashes(script: str, tables: dict, bases: list):
    """(note, data): a column the script compares with the hash of another holds that hash, in some rows or all."""
    for match in re.finditer(_HASHED, script):
        held, function, source = match.group(1).lower(), match.group(2).lower(), match.group(3).lower()
        algorithm = f"sha{match.group(4) or 256}" if function == "sha2" else function
        if algorithm == "sha0":
            algorithm = "sha256"
        if algorithm not in ("md5", "sha1", "sha224", "sha256", "sha384", "sha512"):
            continue
        for table, columns in tables.items():
            names = [c[0].lower() for c in columns]
            if held not in names or source not in names:
                continue
            at, of = names.index(held), names.index(source)
            for base in bases:
                rows = base.get(table) or []
                for step, label in ((1, "every row"), (2, "every other row"), (max(len(rows), 1), "one row")):
                    new = [tuple(hashlib.new(algorithm, str(row[of]).encode()).hexdigest()
                                 if i == at and n % step == 0 and row[of] is not None else cell
                                 for i, cell in enumerate(row)) for n, row in enumerate(rows)]
                    if new:
                        yield f"{held} holding the hash of {source} in {label}", {**base, table: new}


def fractions(script: str, tables: dict, keys: dict, bases: list):
    """(note, data): one decimal fraction repeated in a floating column that is summed or averaged. Its total has more
    digits than a short printout shows."""
    if not re.search(r"(?i)\b(sum|avg)\s*\(", script):
        return
    for table, columns in tables.items():
        floats = [i for i, c in enumerate(columns) if family(c[1]) == "float"]
        unique = {i for key in keys.get(table, []) for i in key}
        for base in bases:
            rows = base.get(table) or []
            if not (floats and rows):
                continue
            for count in (3, 8):
                new = [tuple(0.1 if i in floats else n + 1 if i in unique and family(columns[i][1]) == "integer" else cell
                             for i, cell in enumerate(rows[0])) for n in range(count)]
                yield f"{count} rows of 0.1 in {table}", {**base, table: new}


def column_patterns(script: str, tables: dict, bases: list):
    """(note, data): a column used as a LIKE, SIMILAR TO or regular expression pattern holds one that matches the
    column it is matched against, with and without its escape character."""
    for match in re.finditer(r"(?i)(?:\w+\.)?(\w+)\s+(?:not\s+)?(?:similar\s+to|i?like|regexp|rlike|~\*?)\s+"
                             r"(?:\w+\.)?([a-z_]\w*)(?:\s+escape\s+(?:\w+\.)?([a-z_]\w*))?", script):
        subject, pattern, escape = (match.group(i).lower() if match.group(i) else None for i in (1, 2, 3))
        holds = {t: [c[0].lower() for c in cols] for t, cols in tables.items()}
        first = next((t for t, names in holds.items() if subject in names), None)
        second = first if first and pattern in holds[first] else next((t for t, n in holds.items() if pattern in n), None)
        if not first or not second:
            continue
        texts = ("ab-1", "AB_2", "a%c", "xy 3")
        shapes = (lambda v: v, lambda v: v[:2] + "%", lambda v: "%" + v[-1], lambda v: "zz%")
        for base in bases:
            if not (base.get(first) and base.get(second)):
                continue
            for held in (None, "\\", "#") if escape in holds[second] else ("",):
                data = dict(base)
                for table in dict.fromkeys((first, second)):
                    rows, new = data[table], []
                    for n in range(8):
                        row = list(rows[n % len(rows)])
                        for i, name in enumerate(holds[table]):
                            if name == "id" or name.endswith("_id"):
                                row[i] = n + 1
                        text = texts[n % 4]
                        if table == first:
                            row[holds[table].index(subject)] = text
                        if table == second:
                            row[holds[table].index(pattern)] = shapes[(n // 4 + n) % 4](text)
                            if escape in holds[table]:
                                row[holds[table].index(escape)] = held
                        new.append(tuple(row))
                    data[table] = new
                yield f"patterns that match {subject} in {first}", data


def small_powers(script: str, tables: dict, bases: list):
    """(note, data): a large exponent in one column and large amounts beside it, for x * power(10, -places)."""
    found = re.search(r"(?i)\bpower\s*\(\s*10(?:\.0*)?\s*,\s*-\s*(?:\w+\.)?(\w+)\s*\)", script)
    if not found:
        return
    used = {w.lower() for w in re.findall(r"\w+", script)}
    for table, columns in tables.items():
        names = [c[0].lower() for c in columns]
        if found.group(1).lower() not in names:
            continue
        at = names.index(found.group(1).lower())
        amounts = [i for i, c in enumerate(columns) if i != at and family(c[1]) == "numeric" and names[i] in used]
        for base in bases:
            rows = base.get(table) or []
            for places in (18, 20, 24) if rows else ():
                new = [tuple(places if i == at else Decimal("12345678901234567890123456789") if i in amounts else cell
                             for i, cell in enumerate(row)) for row in rows]
                yield f"large amounts and {places} decimal places in {table}", {**base, table: new}


def segments(script: str, tables: dict, bases: list):
    """(note, data): every row of a table holding two points gets one of a set of related segments."""
    points = list(dict.fromkeys((a.lower(), b.lower()) for a, b in _POINT.findall(script)))
    if len(points) < 2:
        return
    wanted = points[0] + points[1]
    joined = {m.group(1).lower() for m in re.finditer(r"(?i)\b\w+\.(\w+)\s*=\s*\w+\.\1\b", script)}
    for table, columns in tables.items():
        names = [c[0].lower() for c in columns]
        if not all(name in names for name in wanted):
            continue
        for base in bases:
            rows = base.get(table) or []
            if not rows:
                continue
            for scale in ((1, Decimal("0.1")) if any(family(c[1]) in ("numeric", "float") for c in columns) else (1,)):
                new = []
                for n, segment in enumerate(_SEGMENTS):
                    row = list(rows[0])
                    for name, value in zip(wanted, segment):
                        row[names.index(name)] = value * scale
                    for i, name in enumerate(names):
                        if name not in wanted and name not in joined and family(columns[i][1]) == "integer":
                            row[i] = n + 1          # keys differ from row to row
                    new.append(tuple(row))
                yield f"related segments in {table}", {**base, table: new}
            break


def family(kind: str) -> str:
    """The value family of a column type as either server spells it."""
    base = kind.lower().split("(")[0].strip()
    if base.endswith("[]"):
        return "other"
    if "char" in base or "text" in base or base in ("enum", "set"):
        return "text"
    if "int" in base.split(" ")[0] and base not in ("interval", "point", "multipoint"):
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
    # key columns too: a repeated key is dropped before the rows are compared
    free = [(t, i, c[0].lower(), family(c[1])) for t, cols in tables.items() for i, c in enumerate(cols)]
    out = []
    paths = documents(plain)
    if paths:                                   # not a listed change: the generator only lacks the documents
        used = {w.lower() for w in re.findall(r"\w+", blanked)}
        columns = [(t, i) for t, i, name, kind in free if kind in ("json", "text") and name in used]
        out.append((Change("json-paths", after, re.compile(r"\$\."), "none", tuple(paths), "", ""), columns, True))
    breaks = line_breaks(plain)
    if breaks:
        used = {w.lower() for w in re.findall(r"\w+", blanked)}
        columns = [(t, i) for t, i, name, kind in free if kind == "text" and name in used]
        out.append((Change("line-breaks", after, re.compile("."), "text", tuple(breaks), "", ""), columns, True))
    xml = xml_texts(plain) if before < (12,) <= after else []
    if xml:
        used = {w.lower() for w in re.findall(r"\w+", blanked)}
        columns = [(t, i) for t, i, name, kind in free if kind == "xml" and name in used]
        out.append((Change("xml-text", after, re.compile("."), "none", tuple(xml), "", ""), columns, True))
    searched = search_texts(plain)
    if searched:
        used = {w.lower() for w in re.findall(r"\w+", blanked)}
        columns = [(t, i) for t, i, name, kind in free if kind == "text" and name in used]
        out.append((Change("search-words", after, re.compile("."), "text", tuple(searched), "", ""), columns, True))
    for call in re.finditer(r"(?i)\bto_char\s*\(\s*(?:\w+\.)?(\w+)\s*,", plain):
        columns = [(t, i) for t, i, name, kind in free if kind == "float" and name == call.group(1).lower()]
        out.append((Change("special-numbers", after, re.compile("."), "float", ("NaN", "Infinity", "-Infinity"), "",
                           ""), columns, True))
    for call in re.finditer(r"(?i)\bwidth_bucket\s*\(\s*(?:\w+\.)?(\w+)\s*,\s*(-?[\d.]+)\s*,\s*(-?[\d.]+)\s*,"
                            r"\s*([1-9]\d*)\s*\)", plain):
        values = borders(call.group(2), call.group(3), int(call.group(4)))
        columns = [(t, i) for t, i, name, kind in free if name == call.group(1).lower()]
        out.append((Change("bucket-borders", after, re.compile("."), "numeric", tuple(values), "", ""), columns, True))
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
                    kind = {"json-paths": "JSON documents", "line-breaks": "texts with line breaks",
                            "bucket-borders": "bucket borders", "search-words": "forms of the searched words",
                            "special-numbers": "NaN and Infinity",
                            "xml-text": "XML with CDATA and entities"}.get(change.id, "release-note values")
                    note = (f"{kind} in {table}.{column[0]}" if value is None
                            else f"with {value!r} in {table}.{column[0]}")
                    yield change, note, {**base, table: new}


def listed(found: list) -> list[dict]:
    """The changes worth telling the reader about when no rows showed a difference."""
    return [{"id": c.id, "version": ".".join(map(str, c.version)), "description": c.what, "source": c.url}
            for c, columns, read in found if read and c.values and c.family not in ("any", "none")]
