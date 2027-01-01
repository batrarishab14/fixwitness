"""`fixwitness upgrade postgres --from 11 --to 17`: the same script on two PostgreSQL versions started from images.

The comparison is the one `upgrade mysql` makes (mysqlupgrade.compare). Both databases get the schema as written,
the C.UTF-8 locale (an image's own libraries must not change how text sorts) and the UTC time zone. A difference is
also dropped when either server's answer changes with the planner's choices, as a LIMIT over ties can.
"""
from __future__ import annotations

import datetime as dt
import random
import re

from fixwitness import engineverify as ev
from fixwitness import mysqlupgrade as core
from fixwitness import serverdb

_UNREPEATABLE = re.compile(r"(?i)\b(now|random|gen_random_uuid|uuid_generate_v\w+|clock_timestamp|timeofday|"
                           r"statement_timestamp|transaction_timestamp|nextval|setseed)\s*\(|"
                           r"\b(current_date|current_time|current_timestamp|localtime|localtimestamp|tablesample)\b|"
                           r"'(now|today|tomorrow|yesterday)'")
_PLANNER = ("enable_hashagg", "enable_sort", "enable_hashjoin", "enable_seqscan", "enable_nestloop")
_SPLIT = re.compile(r"(\$(\w*)\$.*?\$\2\$|'(?:[^']|'')*'|\"[^\"]*\"|--[^\n]*|/\*.*?\*/|;)", re.S)


def split_statements(script: str) -> list[str]:
    """The statements of a script; semicolons inside strings, comments and dollar quotes do not end one."""
    parts, start = [], 0
    for m in _SPLIT.finditer(script):
        if m.group(1) == ";":
            parts.append(script[start:m.start()])
            start = m.end()
    parts.append(script[start:])
    return [p.strip() for p in parts if ev._NOISE.sub(" ", p).strip()]


class PostgresSide(serverdb.Engine):
    name, driver, port = "postgres", "psycopg", 5432
    image = "postgres:17"
    user_name = "postgres"
    planner_off: tuple[str, ...] = ()

    @staticmethod
    def server_env(password):
        return {"POSTGRES_PASSWORD": password}

    def connect(self):
        import psycopg
        con = psycopg.connect(host=self.host, port=self.port, user=self.user, password=self.password,
                              dbname=self.database or "postgres", autocommit=True, connect_timeout=10)
        con.execute("SET timezone = 'UTC'")
        con.execute("SET statement_timeout = '30s'")
        from psycopg.types.string import TextLoader
        for kind in ("date", "timestamp", "timestamptz", "interval"):
            con.adapters.register_loader(kind, TextLoader)       # Python cannot hold 'infinity' or a year past 9999
        for setting in self.planner_off:
            con.execute(f"SET {setting} = off")
        return con

    def create_space(self):
        con = self.connect()
        con.execute(f"CREATE DATABASE {self.space} TEMPLATE template0 ENCODING 'UTF8' LC_COLLATE 'C.UTF-8' "
                    "LC_CTYPE 'C.UTF-8'")
        con.close()
        self.database = self.space

    def drop_space(self):
        self.database = None
        con = self.connect()
        con.execute(f"DROP DATABASE {self.space}")
        con.close()

    def tables(self, cur):
        cur.execute("SELECT schemaname || '.' || tablename FROM pg_tables WHERE schemaname NOT IN "
                    "('pg_catalog', 'information_schema')")
        return [r[0].removeprefix("public.") for r in cur.fetchall()]

    def columns(self, cur, table):
        cur.execute("SELECT a.attname, format_type(a.atttypid, a.atttypmod), NOT a.attnotnull, "
                    "(SELECT array_agg(e.enumlabel::text ORDER BY e.enumsortorder) FROM pg_enum e "
                    " WHERE e.enumtypid = a.atttypid) FROM pg_attribute a WHERE a.attrelid = %s::regclass "
                    "AND a.attnum > 0 AND NOT a.attisdropped AND coalesce(to_jsonb(a) ->> 'attgenerated', '') = '' ORDER BY a.attnum",
                    (self.quote(table),))
        out = []
        for name, kind, nullable, labels in cur.fetchall():
            size = re.match(r"character(?: varying)?\((\d+)\)", kind)
            if labels:
                kind = "enum(" + ",".join("'" + label.replace("'", "''") + "'" for label in labels) + ")"
            out.append((name, kind, nullable, int(size.group(1)) if size else None))
        return out


_FORMAT_TOKENS = {"YYYY": ("2024", "2020"), "MONTH": ("March",), "MON": ("Mar", "Jan"), "HH24": ("10", "23", "00"),
                  "HH12": ("09", "11"), "HH": ("09", "11"), "MM": ("03", "01", "12"), "DD": ("05", "29", "01"),
                  "MI": ("00", "30"), "SS": ("00", "59"), "MS": ("250",), "US": ("250000",), "YY": ("24",),
                  "TZH": ("+02", "-05", "+00"), "TZM": ("00", "30"), "TZ": ("UTC", "EST"), "OF": ("+02",),
                  "AM": ("AM", "PM"), "PM": ("AM", "PM")}
_CAST_SAMPLES = {"date": ("2024-03-05", "2020-02-29"), "timestamp": ("2024-03-05 10:30:00", "2024-03-05T23:59:59"),
                 "int": ("1", "12", "0", "-3"), "numeric": ("1.5", "0.10", "12"), "json": ('{"a": 1}', "[1, 2]")}


def _formatted(rnd, template: str) -> str:
    """A string that to_date and to_timestamp read with this template."""
    def one(m):
        if m.group(0).startswith('"'):
            return m.group(0)[1:-1]
        return rnd.choice(_FORMAT_TOKENS[m.group(0).upper()])
    return re.sub(r'(?i)"[^"]*"|' + "|".join(sorted(_FORMAT_TOKENS, key=len, reverse=True)), one, template)


def _similar_regex(pattern: str, escape: str) -> str:
    """A SIMILAR TO pattern as a Python regular expression."""
    out, chars = [], iter(pattern)
    for c in chars:
        if escape and c == escape:
            out.append(re.escape(next(chars, "")))
        else:
            out.append({"%": ".*", "_": ".", ".": r"\.", "^": r"\^", "$": r"\$"}.get(c, c))
    return "".join(out)


def text_shapes(script: str, rnd) -> dict[str, list[str]]:
    """{column: strings the script can read there}: what a format template, a pattern match or a cast asks of a
    text column. Random text would fail or be filtered out on every row."""
    shapes: dict[str, list[str]] = {}
    name, literal = r'"?(\w+)"?', r"'((?:[^']|'')*)'"

    def add(column, values):
        shapes.setdefault(column.lower(), []).extend(v for v in values if v is not None)

    for m in re.finditer(rf"(?i)\bto_(?:timestamp|date)\s*\(\s*(?:\w+\.)?{name}\s*,\s*{literal}", script):
        template = m.group(2).replace("''", "'")
        values = [_formatted(rnd, template) for _ in range(12)]
        # the other common spelling of date and time: ISO's T where the template has a space, and the reverse
        other = [v.replace(" ", "T", 1) if " " in v else v.replace("T", " ", 1) for v in values[:4]]
        add(m.group(1), values + other)
    for m in re.finditer(rf"(?i)\b{name}\s+(?:not\s+)?similar\s+to\s+{literal}(?:\s+escape\s+{literal})?", script):
        escape = "\\" if m.group(3) is None else m.group(3)
        add(m.group(1), _matches(_similar_regex(m.group(2).replace("''", "'"), escape)))
    for m in re.finditer(rf"(?i)\b{name}\s*!?~\*?\s*{literal}", script):
        add(m.group(1), _matches(m.group(2).replace("''", "'")))
    for m in re.finditer(rf"(?i)\b{name}\s*::\s*(date|timestamp|int|numeric|json)\w*", script):
        add(m.group(1), _CAST_SAMPLES[m.group(2).lower()])
    return shapes


def _matches(regex: str) -> list[str]:
    """Strings around one that the pattern matches. A back-reference is sampled as a second copy of its group."""
    from fixwitness import sqlequiv
    groups = re.findall(r"(?<!\\)\(([^()]*)\)", regex)
    if re.search(r"\\[1-9]", regex):
        repeated = [s for s in (_repeated(regex, groups, random.Random(f"{regex}{n}")) for n in range(4)) if s]
        if repeated:
            return repeated + [s + " x" for s in repeated] + ["x " + s for s in repeated]
    plain = re.sub(r"\\([1-9])", lambda m: f"(?:{groups[int(m.group(1)) - 1]})" if int(m.group(1)) <= len(groups)
                   else m.group(0), regex)
    rnd = random.Random(plain)
    others = [s for s in (_random_match(plain, rnd) for _ in range(24)) if s is not None]
    found = sqlequiv.regex_example(plain) or (others[0] if others else None)
    if not found:
        return []
    bigger = found.replace("0", "12")
    return [found, found, bigger, found + "1", found + "12", found.lower(), "x" + found] + others


def _repeated(regex: str, groups: list, rnd) -> str | None:
    """A string for a pattern with back-references: each referred group gets one text, used in both places."""
    for number, group in enumerate(groups, 1):
        if f"\\{number}" not in regex:
            continue
        text = _random_match(group.strip("^$"), rnd)
        if not text:
            return None
        anchored = "^" if group.startswith("^") else ""
        regex = regex.replace(f"({group})", anchored + re.escape(text), 1).replace(f"\\{number}", re.escape(text))
    return _random_match(regex.removeprefix("^").removesuffix("$"), rnd)


def _random_match(pattern: str, rnd) -> str | None:
    """One string the pattern matches in full, with random choices; None for a construct this does not sample."""
    from re import _parser
    classes = {"CATEGORY_DIGIT": "0123456789", "CATEGORY_WORD": "ab1_", "CATEGORY_SPACE": " "}

    def walk(items):
        out = []
        for op, arg in items:
            kind = str(op)
            if kind == "LITERAL":
                out.append(chr(arg))
            elif kind == "ANY":
                out.append(rnd.choice("a1 _-"))
            elif kind == "IN":
                pool = []
                for sub_op, sub_arg in arg:
                    if str(sub_op) == "LITERAL":
                        pool.append(chr(sub_arg))
                    elif str(sub_op) == "RANGE":
                        pool += [chr(rnd.randint(*sub_arg))]
                    elif str(sub_op) == "CATEGORY":
                        pool += rnd.choice(classes.get(str(sub_arg), "a-"))
                    else:
                        raise ValueError(sub_op)
                out.append(rnd.choice(pool))
            elif kind in ("MAX_REPEAT", "MIN_REPEAT"):
                low, high, sub_items = arg
                out += [walk(sub_items) for _ in range(rnd.randint(low, min(high, low + 4)))]
            elif kind == "SUBPATTERN":
                out.append(walk(arg[-1]))
            elif kind == "BRANCH":
                out.append(walk(rnd.choice(arg[1])))
            elif kind != "AT":
                raise ValueError(kind)
        return "".join(out)

    try:
        text = walk(_parser.parse(pattern))
        return text if re.fullmatch(pattern, text) else None
    except (ValueError, re.error):
        return None


def xml_paths(script: str) -> list[str]:
    """The paths a script reads from XML: xpath() arguments, and the row and column paths of XMLTABLE."""
    literal = r"'((?:[^']|'')*)'"
    paths = re.findall(rf"(?i)\bxpath(?:_exists)?\s*\(\s*{literal}", script)
    for table in re.finditer(rf"(?i)\bxmltable\s*\(\s*{literal}", script):
        row = table.group(1)
        paths += [row] + [f"{row}/{p}" for p in re.findall(rf"(?i)\bpath\s+{literal}", script[table.end():])]
    return paths


def xml_document(rnd, paths: list[str]) -> str:
    """A small document holding the elements and attributes the paths name, written on one line."""
    tree: dict = {}
    for path in paths:
        node = tree
        for step in re.sub(r"\[[^\]]*\]", "", path).split("/"):
            if re.fullmatch(r"@?[A-Za-z_][\w.-]*", step):
                node = node.setdefault(step, {})

    def text():
        return rnd.choice(["1 Main St", "Oslo", "12", "a", "R&amp;D", ""])

    def element(tag, children, depth):
        attributes = "".join(f' {name[1:]}="{text()}"' for name in children if name.startswith("@") and
                             rnd.random() < 0.9)
        elements = {t: c for t, c in children.items() if not t.startswith("@")}
        if elements:
            times = [2, 1, 1, 0] if depth == 0 else [1, 1, 1, 0, 2]
            inner = "".join(element(t, c, depth + 1) for t, c in elements.items() for _ in range(rnd.choice(times)))
        else:
            shape = rnd.random() if depth < 3 else 1
            inner = (f"<street>{text()}</street><city>{text()}</city>" if shape < 0.3 else
                     f"{text()} <b>{text()}</b> {text()}" if shape < 0.5 else text())
        return f"<{tag}{attributes}>{inner}</{tag}>"

    top = list(tree.items())[:1] or [("a", {})]
    return element(top[0][0], top[0][1], 0)


class PgRunner(ev.Runner):
    def pg_create(self, statements: list[str]) -> None:
        self._setup.append(("pg_create", (statements,)))      # renew() repeats it in a fresh database
        con = self.engine.connect()
        try:
            for statement in statements:
                con.execute(statement)
        finally:
            con.close()

    def _rows(self, rows) -> list:
        out = [tuple(ev.printed(v) for v in r) for r in rows]
        return out if self.ordered else sorted(out)

    def load(self, data: dict) -> None:
        e = self.engine
        con = e.connect()
        cur = con.cursor()
        cur.execute("SET session_replication_role = replica")     # foreign keys do not decide the loading order
        if data:
            cur.execute("TRUNCATE " + ", ".join(e.quote(t) for t in data) + " CASCADE")
        import psycopg
        for table, rows in data.items():
            if not rows:
                continue
            names = ", ".join(e.quote(c[0]) for c in self.tables[table])
            marks = ", ".join("%s" for _ in self.tables[table])
            insert = f"INSERT INTO {e.quote(table)} ({names}) OVERRIDING SYSTEM VALUE VALUES ({marks})"
            for row in rows:            # one by one, so a row a constraint refuses does not take the input with it
                try:
                    cur.execute(insert, row)
                except (psycopg.errors.IntegrityError, psycopg.errors.DataError):
                    pass
        con.close()


class Values(core.Values):
    """Also fills the column types Postgres enforces: boolean, uuid, interval, json and arrays."""

    def __init__(self, old, new, dialect, seed):
        super().__init__(old, new, dialect, seed)
        script = re.sub(r"--[^\n]*|/\*.*?\*/", " ", old, flags=re.S)
        self.shapes = text_shapes(script, self.rnd)
        self.to_numeric = bool(re.search(r"(?i)::\s*(numeric|decimal)\b|\bas\s+(numeric|decimal)\b", script))
        self.close = False              # large numbers a small step apart, where rounding inside an aggregate shows
        self.xpaths = xml_paths(script)

    def make(self, column, kind, nullable, length):
        rnd = self.rnd
        base = kind.split("(")[0].strip()
        shaped = self.shapes.get(column.lower())
        if shaped and ("char" in base or base == "text") and not kind.endswith("[]"):
            if nullable and rnd.random() < (0.02 if self.dense else self.nulls):
                return None
            return rnd.choice(shaped)[: length if length and length > 0 else None]
        if base == "bigint" and not kind.endswith("[]") and not column.lower().endswith("id") and rnd.random() < 0.15:
            return rnd.choice([1, 3, 20]) * 1024 ** rnd.choice([2, 3, 4, 5]) + rnd.choice([0, 1, 512])
        if base == "xml" and not kind.endswith("[]"):
            return None if nullable and rnd.random() < 0.1 else xml_document(rnd, self.xpaths)
        if base in ("double precision", "real") and not kind.endswith("[]"):
            if self.close:
                return 100_000_000 + rnd.choice([0.0, 0.01, 0.02, 0.03])
            asked = any("infinity" in s.lower() for s in self.strings)
            if (asked and rnd.random() < 0.3) or (self.to_numeric and rnd.random() < 0.08):
                return rnd.choice(["infinity", "infinity", "-infinity"])
        special = base in ("boolean", "uuid", "interval", "json", "jsonb", "bytea", "point", "box", "circle", "line") \
            or kind.endswith("[]")
        if base.startswith(("date", "timestamp")) and not kind.endswith("[]") and "infinity" in \
                " ".join(self.strings).lower() and rnd.random() < 0.25:
            return rnd.choice(["infinity", "infinity", "-infinity"])
        if not special:
            if base == "integer":
                kind = "int" + kind[len("integer"):]
            value = super().make(column, kind, nullable, length)
            return self.vary(base, kind, length, value)
        if nullable and rnd.random() < (0.02 if self.dense else self.nulls):
            return None
        if base == "boolean" and not kind.endswith("[]"):
            return rnd.choice([True, False])
        if kind.endswith("[]"):
            item = kind[:-2]
            return [self.make(column, item, False, None) for _ in range(rnd.choice([0, 1, 2, 3]))]
        if base == "uuid":
            return f"00000000-0000-0000-0000-00000000000{rnd.randint(1, 4)}"
        if base == "interval":
            return rnd.choice(["1 day", "2 hours", "1 month", "1 year 2 months", "90 minutes", "-1 day"])
        if base == "line":
            return "{%d,%d,%d}" % (rnd.choice([1, 2, -1, 3]), rnd.choice([1, -1, 2, 0]), rnd.choice([0, 1, -5, 10]))
        if base in ("point", "box", "circle"):
            x, y = rnd.choice([0, 1, 5, 10, 20, -1]), rnd.choice([0, 1, 5, 10, 20, -1])
            return {"point": f"({x},{y})", "box": f"(({x},{y}),({x + 5},{y + 5}))", "circle": f"<({x},{y}),5>"}[base]
        if base == "bytea":
            return rnd.choice([b"a", b"b"])
        keys = [s for s in self.strings if s.isidentifier()][:4] or ["a", "b"]
        return rnd.choice(['{%s}' % ", ".join(f'"{k}": {rnd.choice([1, 2, 3])}' for k in keys), '{"a": "b"}', "[1, 2]", "{}"])

    def vary(self, base: str, kind: str, length: int | None, value):
        """Values that show how a version prints or splits things: decimals no binary number holds exactly, text of
        several words, punctuation and lines."""
        rnd = self.rnd
        if value is None or self.wanted.get(base):
            return value
        if base in ("double precision", "real", "numeric", "decimal") and not re.search(r",0\)", kind) \
                and rnd.random() < 0.4:
            value = rnd.choice([0.1, 0.3, 0.7, 1.1, 1.3, 2.3, 3.35])
            return value
        if isinstance(value, str) and ("char" in base or base == "text") and rnd.random() < 0.35:
            words = [w for s in self.strings for w in re.split(r"[^A-Za-z0-9]+", s) if w][:8] or ["red", "box"]
            picked = [rnd.choice(words + ["room", "12", "Main"]) for _ in range(rnd.choice([2, 3]))]
            value = rnd.choice([" ", " ", "\n", "_", "-", ", ", " and "]).join(picked)
            return value[: length if length and length > 0 else None]
        return value


class Flavor(core.Flavor):
    name = "PostgreSQL"
    dialect = "postgres"
    ties = False

    def split(self, script):
        return split_statements(script)

    schema = ""

    def create(self, runner, schema_text, script, version):
        self.schema = schema_text
        # a function, aggregate or view the script leaves behind would make its next run fail
        runner.fresh = bool(re.search(r"(?i)\b(create|alter|drop)\b", ev._NOISE.sub(" ", script)))
        try:
            runner.pg_create(split_statements(schema_text))
        except Exception as exc:
            raise core._Stop("NEEDS_SCHEMA", f"--schema cannot be run on PostgreSQL {version}: {ev._short(exc)}") from exc

    def keys(self, runner):
        con = runner.engine.connect()
        keys = {}
        for table, cols in runner.tables.items():
            names = [c[0] for c in cols]
            found = con.execute(
                "SELECT i.indexrelid, a.attname FROM pg_index i JOIN pg_attribute a ON a.attrelid = i.indrelid AND "
                "a.attnum = ANY(i.indkey) WHERE i.indisunique AND i.indrelid = %s::regclass",
                (runner.engine.quote(table),)).fetchall()
            grouped: dict = {}
            for index, column in found:
                grouped.setdefault(index, []).append(names.index(column))
            keys[table] = list(grouped.values())
        con.close()
        return keys

    def order_shape(self, script):
        import sqlglot
        from sqlglot import exp
        try:
            tree = [t for t in sqlglot.parse(script, read="postgres") if isinstance(t, exp.Query)][-1]
        except Exception:
            return ([] if re.search(r"(?i)\border\s+by\b", ev._NOISE.sub(" ", script)) else None), False
        order = tree.args.get("order")
        if order is None:
            return None, False                      # Postgres never promised an order without ORDER BY
        outputs = tree.selects
        names = []
        for item in order.expressions:
            key = item.this
            if isinstance(key, exp.Literal) and not key.is_string and 0 < int(key.this) <= len(outputs):
                names.append(outputs[int(key.this) - 1].alias_or_name.lower())
            elif isinstance(key, exp.Column):
                names.append(key.name.lower())
            else:
                names += [o.alias.lower() for o in outputs if isinstance(o, exp.Alias) and o.this == key]
        return [n for n in names if n], False

    def values(self, script, seed, runner):
        values = Values(script, script, "postgres", seed)
        for column, wanted in ev.column_hints(self.schema)[0].items():       # CHECK constraints name values too
            values.wanted.setdefault(column, []).extend(wanted)
        for column, shaped in text_shapes(self.schema, values.rnd).items():
            values.shapes.setdefault(column, []).extend(shaped)
        return values

    def datasets(self, tables, values, count):
        inputs = ev.datasets(tables, values, count)
        if any(kind in ("double precision", "real") for cols in tables.values() for _, kind, _, _ in cols):
            values.close = True
            inputs += [(f"large close numbers, {n} rows",
                        {t: [tuple(values.make(*c) for c in cols) for _ in range(n)] for t, cols in tables.items()})
                       for n in (3, 8, 25)]
            values.close = False
        return inputs

    def steady(self, runners, pair, data, result):
        try:
            for setting in _PLANNER:
                for runner in runners:
                    runner.engine.planner_off = (setting,)
                if pair(data) != result:
                    return False
            return True
        finally:
            for runner in runners:
                runner.engine.planner_off = ()

    def repro(self, runner, data, script, schema_text, before, after):
        lines = [f"-- fixwitness: run on an empty database (locale C.UTF-8, time zone UTC) of PostgreSQL {before} "
                 f"and of {after}", schema_text.strip(), "SET session_replication_role = replica;"]
        for table, cols in runner.tables.items():
            for row in data.get(table, []):
                lines.append(f"INSERT INTO {runner.engine.quote(table)} ({', '.join(c[0] for c in cols)}) "
                             f"VALUES ({', '.join(_literal(v) for v in row)});")
        return "\n".join(lines + ["", script.strip(), ""])


def _literal(value) -> str:
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, list):
        return "'{" + ",".join(str(v) for v in value).replace("'", "''") + "}'"
    if isinstance(value, dt.datetime):
        value = value.isoformat(" ")
    return ev._literal(value, "postgres")


def check(script: str, schema_text: str, before: str, after: str, max_inputs: int = 40, seed: int = 1337,
          urls: tuple[str | None, str | None] = (None, None)) -> dict:
    """Start the two servers, compare, remove them. A server given by URL must be a throwaway one."""
    try:
        refused = ev._REFUSED.search(ev._NOISE.sub(" ", script + "\n" + schema_text))
        if refused:
            return ev._result("unverified", "UNSURE", f"nothing was run: {refused.group(0).upper()} is not run")
        changing = _UNREPEATABLE.search(re.sub(r"--[^\n]*|/\*.*?\*/", " ", script, flags=re.S))
        if changing:
            return ev._result("unverified", "UNSURE",
                              f"nothing was run: {changing.group(0).rstrip('( ')} changes between runs")
        with serverdb.server("postgres", urls[0], cls=PostgresSide, image=f"postgres:{before}") as first, \
                serverdb.server("postgres", urls[1], cls=PostgresSide, image=f"postgres:{after}") as second:
            return core.compare(PgRunner(first, True), PgRunner(second, True), script, schema_text, before, after,
                                max_inputs, seed, flavor=Flavor())
    except core._Stop as stop:
        return ev._result("unverified", stop.status, stop.detail)
    except serverdb.Unavailable as exc:
        return ev._result("error", "UNSURE", f"nothing was run: {exc}")


def render(res: dict, before: str, after: str) -> str:
    return core.render(res, before, after, "postgres", "PostgreSQL")
