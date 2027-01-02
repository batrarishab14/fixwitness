"""`fixwitness airflow OLD.py NEW.py`: which rows does an edit to an Airflow file change?

The SQL of both files is read without running them (fixwitness.airflowsql). Statements whose text changed are run, old
and new, on a throwaway Postgres (fixwitness.pglocal) over the same generated rows, and the rows they return and leave
in the tables are compared. Table definitions that were not given are learned from Postgres's own error messages.

There is no "same" verdict. The answer is DIFFERENT with the rows that show it, STATEMENTS when the file runs other
statements but no row result could be compared, SETTINGS_CHANGED when the SQL is not changed but the schedule, the
tasks, their settings or their order are, or no verdict with the reason.
"""
from __future__ import annotations

import ast
import collections
import random
import logging
import re
import time
from datetime import datetime, timedelta
from dataclasses import dataclass, field
from pathlib import Path

from fixwitness import airflowsql, pglocal, pgsetup

logging.getLogger("sqlglot").setLevel(logging.ERROR)   # its note on a statement it cannot parse is not for the report

DIFFERENT, STATEMENTS, NO_DIFFERENCE, UNVERIFIED = "DIFFERENT", "STATEMENTS", "NO_DIFFERENCE_FOUND", "UNVERIFIED"
SETTINGS = "SETTINGS_CHANGED"
EXIT = {DIFFERENT: 1, STATEMENTS: 3, NO_DIFFERENCE: 3, SETTINGS: 3, UNVERIFIED: 3}
_TYPES = ["integer", "timestamp", "date", "numeric", "boolean", "text", "integer[]", "text[]", "jsonb", "interval",
          "time", "timestamptz", "bigint", "double precision", "geometry", "uuid"]
_POOL = {
    "text": ["a", "b", "1"], "integer": ["1", "2", "3"], "bigint": ["1", "2", "3"], "numeric": ["0.5", "1", "10"],
    "double precision": ["0.5", "1", "10"], "boolean": ["true", "false"],
    "date": ["2024-01-04", "2024-01-05", "2024-01-06", "2023-12-31", "2024-01-01", "2025-01-01"],
    "timestamp": ["2024-01-04 23:30", "2024-01-05 00:00", "2024-01-05 12:00", "2024-01-06 00:00", "2024-01-01 00:00",
                  "2025-01-01 00:00"],
    "timestamptz": ["2024-01-04 23:30+00", "2024-01-05 00:00+00", "2024-01-05 12:00+00", "2024-01-06 00:00+00"],
    "integer[]": ["{1,2}", "{3}"], "text[]": ["{a}", "{b,1}"], "jsonb": ['{"a": 1}', '{"a": 2}'],
    "geometry": ["SRID=4326;POINT(-97.74 30.27)", "SRID=4326;POINT(-97.75 30.28)", "SRID=4326;LINESTRING(-97.74 30.27,-97.75 30.28)"],
    "interval": ["1 hour", "1 day"], "time": ["00:00", "08:30", "23:59"],
    "uuid": ["00000000-0000-4000-8000-000000000001", "00000000-0000-4000-8000-000000000002"],
}
_QUIET = re.compile(r"(?i)^(set|begin|commit|rollback|vacuum|analy[sz]e|lock|grant|revoke|comment)\b")
_ROWLESS = re.compile(r"(?i)^(refresh|drop\s+(index|function|type|sequence)|create\s+(unique\s+)?index|alter|call|do|"
                      r"create\s+extension|msck|select\s+(pg_catalog\.)?setval\s*(?=\())\b")
_RANDOM = re.compile(r"(?i)\b(random|gen_random_uuid|uuid_generate_v4|nextval|setval|timeofday|gen_random_bytes|gen_salt)\s*\(")
_STAR = re.compile(r"(?i)(\bselect\s+(distinct\s+)?|,\s*)(\w+\.)?\*")
_OUTSIDE = re.compile(r"(?i)\b(dblink\w*|pg_sleep\w*|pg_read\w*|pg_ls\w*|pg_terminate\w*|pg_cancel\w*|lo_import|lo_export|set_config)\s*\(")


_NOW = "2024-01-05 12:00:00"
_CLOCK = [(r"\b(?:now|transaction_timestamp|statement_timestamp|clock_timestamp)\s*\(\s*\)", f"TIMESTAMPTZ '{_NOW}+00'"),
          (r"\bcurrent_timestamp\b(?:\s*\(\s*\d\s*\))?", f"TIMESTAMPTZ '{_NOW}+00'"),
          (r"\blocaltimestamp\b(?:\s*\(\s*\d\s*\))?", f"TIMESTAMP '{_NOW}'"),
          (r"\bcurrent_date\b", f"DATE '{_NOW[:10]}'")]


# functions that give a new value each time, and the one value each is fixed at so that rows can be compared
_PINNED = [(r"\b(?:gen_random_uuid|uuid_generate_v4)\s*\(\s*\)", "'00000000-0000-4000-8000-000000000001'::uuid"),
           (r"\brandom\s*\(\s*\)", "(0.5::double precision)"),
           (r"\bnextval\s*\(\s*'[^']*'(?:\s*::\s*regclass)?\s*\)", "(1::bigint)")]
# the database's own catalog: which tables, columns, views and triggers exist
_CATALOG = (r"(?:\b(?:\w+\.)?information_schema\.(?P<view>\w+)\b(?!\s*\()|"
            # names that could also be a column are a catalog only after FROM or JOIN, or with the schema written
            r"(?P<lead>\b(?:from|join)\s+(?=(?:pg_catalog\.)?pg_)|(?<![\w.])(?=pg_catalog\.))?(?<![\w])(?:pg_catalog\.)?"
            r"(?<!\w)pg_(?P<table>class|namespace|tables|matviews|attribute|trigger|indexes|constraint|proc|"
            r"(?(lead)(?:views|type|description|extension)|(?!x)x))\b(?!\s*\())")
_OTHER_CATALOG = re.compile(r"(?i)\b(pg_catalog|information_schema)\.\w+\b(?!\s*\()|\b(from|join)\s+pg_\w+\b(?!\s*\()|"
                            r"\bpg_stat\w*\b(?!\s*\()")
_RESHAPES = re.compile(r"(?i)\b(create|drop|alter)\s+(or\s+replace\s+)?(temp\w*\s+|unlogged\s+|materialized\s+)?(table|view|schema)\b"
                       r"|\bselect\b[^;]*\binto\s+(temp\w*\s+)?(?!strict\b)\w+[\w.]*\s+from\b")
_SEMANTIC = re.compile(r"aggregate function calls cannot (be nested|contain window function calls)"
                       r"|FOR UPDATE is not allowed with aggregate functions")
_FILLED_LIMIT = re.compile(r"(?i)\blimit\s+'1'")   # quoted only where a run-time value was filled in
_PROBE = re.compile(r"(?is)\s*select\s+(?:(?:1|version\(\)|current_database\(\)|current_schema(?:\(\))?|current_user|session_user)"
                    r"(?:\s+as\s+\w+)?\s*,?\s*)+;?\s*")   # a check of the connection: it reads no table
_RUNTIME_COLUMNS = re.compile(r"(?is)\W*insert\s+into\s+[\w.\"]+\s*\(\s*fwx_\w+\s*\)")


def _tolerant_drop(sql: str) -> str:
    return re.sub(r"(?i)\A(\s*drop\s+(?:table|view)\s+)(?!if\s)", r"\1IF EXISTS ", sql)


def _pin_values(sql: str) -> str:
    for pattern, literal in _PINNED:
        sql = _outside_quotes(sql, f"(?i:{pattern})", lambda m, v=literal: v)
    return sql


def _stand_in_catalog(sql: str) -> str:
    """Catalog relations read from made-up tables of our own, whose rows are generated like any other table's: what the
    real database holds is not known."""
    return _outside_quotes(sql, f"(?i:{_CATALOG})",
                           lambda m: f"fw_catalog.cat_is_{m['view'].lower()}" if m["view"]
                           else re.sub(r"(?i)pg_catalog\.$", "", m["lead"] or "") + f"fw_catalog.cat_pg_{m['table'].lower()}")


def _database_signs(source: str) -> bool:
    """Whether the file seems to run SQL that is not written in it."""
    return bool(re.search(r"to_sql|read_sql|\.sql\b|insert_rows|copy_expert|bulk_insert|bulk_load|\bsession\.(add|query|merge|execute|commit|bulk)|\bdbt[\s_\-]|"
                          r"sqlexecutequery|postgresoperator|mysqloperator|sqliteoperator|bigquery\w*operator|"
                          r"snowflakeoperator|\.execute\(|get_records|get_pandas_df|\.get_first\(", _code(source)))


class _No(Exception):
    """No verdict, with the reason."""


@dataclass
class Result:
    status: str
    detail: str
    removed: list = field(default_factory=list)
    added: list = field(default_factory=list)
    witness: dict | None = None
    assumed: list = field(default_factory=list)
    tables: dict = field(default_factory=dict)
    inputs: int = 0
    changes: list = field(default_factory=list)   # schedule, tasks, settings and order, when the SQL is not changed

    def as_dict(self) -> dict:
        """As printed with --json. A statement one file does not write may still run there in a way that is not read, so
        the lists say only where each is written."""
        names = {"removed": "only_in_old", "added": "only_in_new"}
        return {names.get(k, k): v for k, v in self.__dict__.items()}


def _normal(sql: str) -> str:
    """Spacing, comments, a final semicolon and the case of unquoted words do not make a statement different."""
    out = []
    for m in re.finditer(r"""(--[^\n]*|/\*.*?\*/|\s+)|('(?:[^']|'')*'|"[^"]*"|\$(\w*)\$.*?\$\3\$)|([A-Za-z_]\w*)|(.)""", sql, re.S):
        if m[1]:
            continue
        out.append(m[2] or (m[4].lower() if m[4] else m[5]))
    while out and out[-1] == ";":
        out.pop()
    return " ".join(out)


def _split(sql: str) -> list[str]:
    """One string may hold several statements. Each is returned as written."""
    from fixwitness.pgverify import _statements
    try:
        parts = [sql[s[0].start:s[-1].end + 1] for s in _statements(sql)]
    except Exception as exc:
        raise _No(f"could not split a SQL string: {str(exc).splitlines()[0][:120]}") from exc
    return parts or [sql]


def changed(old: list, new: list) -> tuple[list, list]:
    """(statements only the old file has, statements only the new file has). One both files write is in neither list,
    however often each writes it: that does not say how often it runs."""
    a = [(part, s) for s in old for part in _split(s.text)]
    b = [(part, s) for s in new for part in _split(s.text)]

    def extra(mine, theirs):
        seen = {_normal(p) for p, _ in theirs}
        return [airflowsql.Statement(part.strip(), s.line, s.assumed) for part, s in mine
                if _normal(part) not in seen and not _QUIET.match(airflowsql._strip_comments(part))]

    return extra(a, b), extra(b, a)


_UNITS = {"second": 1, "minute": 60, "min": 60, "hour": 3600, "day": 86400, "week": 7 * 86400, "month": 30 * 86400,
          "mon": 30 * 86400, "year": 365 * 86400}


def _windows(queries: list[str]) -> set:
    """How far back from the fixed clock the statements reach: `INTERVAL '7 days'`, `CURRENT_DATE - 7`."""
    unit = "(" + "|".join(sorted(_UNITS, key=len, reverse=True)) + ")s?"
    spans = set()
    for sql in queries:
        for n, u in (re.findall(rf"(?i)\binterval\s*'?\s*(\d+)\s*'?\s*{unit}\b", sql)
                     + re.findall(rf"(?i)'\s*(\d+)\s*{unit}\s*'\s*::\s*interval", sql)):
            spans.add(int(n) * _UNITS[u.lower()])
        for u, n in re.findall(rf"(?i)\bmake_interval\s*\(\s*{unit}\s*=>\s*(\d+)", sql):
            spans.add(int(n) * _UNITS[u.lower()])
        spans.update(int(n) * 86400 for n in re.findall(rf"'{_NOW[:10]}[^']*'(?:::\w+)?\)?\s*-\s*(\d+)\b", sql))
    return {s for s in spans if 0 < s <= 20 * 365 * 86400}


def _around(spans: set, kind: str) -> list[str]:
    """Moments just inside and just outside each of those reaches, so that a changed window separates rows."""
    now, out = datetime.fromisoformat(_NOW), []
    for span in sorted(spans):
        edge, step = now - timedelta(seconds=span), timedelta(seconds=max(1, min(span // 4, 43200)))
        if kind == "date":
            out += [(edge + timedelta(days=d)).date().isoformat() for d in (-1, 0, 1)]
        else:
            zone = "+00" if kind == "timestamptz" else ""
            out += [(edge + d).strftime("%Y-%m-%d %H:%M:%S") + zone for d in (-step, step)]
    return out


def _values(queries: list[str]) -> set:
    """The values written in the statements: quoted text and numbers."""
    found = set()
    for sql in queries:
        text = re.sub(r"(?i)\bselect\s+1\b", "select", airflowsql._strip_comments(sql))
        for quoted, number in re.findall(r"'((?:[^']|'')*)'|(?<![\w.$])(\d+(?:\.\d+)?)(?![\w.])", text):
            listed = quoted.startswith("{") and quoted.endswith("}")
            found.update([v.strip() for v in quoted[1:-1].split(",")] if listed else [number or quoted])
    return found


def _replaced(a: list[str], b: list[str]) -> bool:
    """A value swapped for another, or a time zone named on one side only: rows that tell those apart may be very
    particular, so finding none says little."""
    old, new = _values(a), _values(b)
    zones = [{z.lower() for q in side for z in re.findall(r"(?i)\bat\s+time\s+zone\s+'([^']+)'", q)} for side in (a, b)]
    return bool(old - new and new - old) or zones[0] != zones[1]


_DEFINES = re.compile(r"(?is)^\s*(alter\b|create\s+(unique\s+)?index\b"
                      r"|create\s+(or\s+replace\s+)?((global|local|temp|temporary|unlogged)\s+)*table\b(?!.*\bas\s*\(?\s*(select|with)\b))")


def _definitions_changed(removed: list[str], added: list[str]) -> bool:
    """A table or index is defined differently, which rows put into it need not show."""
    def defined(queries):
        plain = (re.sub(r"[\s\"]+", "", airflowsql._strip_comments(q).lower()).replace("ifnotexists", "").rstrip(";")
                 for q in queries if _DEFINES.match(airflowsql._strip_comments(q)))
        return set(plain)
    return defined(removed) != defined(added)


def _filled_alike(gone: list, came: list, old_all: list = (), new_all: list = ()) -> tuple[list, list, bool]:
    """Without the statements that differ only where one file fills a name in while it runs and the other writes more
    of it: `FROM stg_{t}` and `FROM stg_orders` may be one and the same, so neither is called removed or added. A
    filled-in statement that both files hold, such as one run in a loop, can stand for one that only one of them
    writes out, so each side is held against all of the other file's statements."""
    written = lambda normal: len(re.sub(r"fwx_\w+", "", normal))
    # the rows of a VALUES list are as many as are handed over, which a file may leave to the run
    normal = lambda s: re.sub(r"'1'(?: , '1')+", "'1'", _normal(s.text))

    def shape_of(text: str):
        parts, holes = [""], 0
        for i, token in enumerate(text.split(" ")):
            parts[-1] += " " if i else ""
            if token.startswith("'"):   # a placeholder in quotes stands for a value, not for a name
                parts[-1] += token
                continue
            first, *more = re.split(r"fwx_\w+", token)
            parts[-1] += first
            parts += more
            holes += len(more)
        words = "".join(parts).split()
        if not holes or len(words) < 2 and [w.lower() for w in words] != ["truncate"]:
            return None
        name = r"\w+(?: \. \w+)*"
        out = re.escape(parts[0])
        for before, after in zip(parts, parts[1:]):   # between brackets one name may stand for a list of them
            listed = before.rstrip().endswith("(") and after.lstrip().startswith(")")
            out += (rf"{name}(?: , {name})*" if listed else name) + re.escape(after)
        return re.compile(out)

    def matched(mine: list, others: list) -> set:
        theirs = [(y, shape_of(y)) for y in {normal(s) for s in others}]
        found = set()
        for i, s in enumerate(mine):
            x = normal(s)
            p = shape_of(x)
            if any(p and written(y) > written(x) and p.fullmatch(y) or q and written(x) > written(y) and q.fullmatch(x)
                   for y, q in theirs):
                found.add(i)
        return found

    left, right = matched(gone, [*came, *new_all]), matched(came, [*gone, *old_all])
    return ([s for i, s in enumerate(gone) if i not in left], [s for j, s in enumerate(came) if j not in right],
            bool(left or right))


def _unwrap_copy(sql: str) -> str:
    m = re.match(r"(?is)^copy\s*\((.*)\)\s*to\b.*$", airflowsql._strip_comments(sql))
    return m[1] if m else sql


class _World:
    """The tables the changed statements use, as far as they are known."""

    def __init__(self, queries: list[str], declared: dict, split: int):
        import sqlglot
        from sqlglot import exp
        self.tables: dict = {}
        self.fixed: set = set()
        self.unique: dict = {}
        self.named: dict = {}    # table -> {constraint name: columns}
        self.written: set = set()
        self.schemas: set = set()
        self.stubs: dict = {}
        self.folds = any(re.search(r"(?i)\b(trim|btrim|ltrim|rtrim|lower|upper|initcap|ilike)\b", q) for q in queries)
        self.zone = "timestamp"   # the type tried for a column that is moved between time zones
        self.names = list(dict.fromkeys(n.lower() for q in queries for n in re.findall(r"\bfwx_\w+", q)))
        self.filled: dict = {}   # run-time name -> the literal it was given
        self.banned: set = set()
        shared = lambda part: {m.lower() for q in part for m in re.findall(r'([\w.]+)\s*\(', q.replace('"', ""))}
        self.both = shared(queries[:split]) & shared(queries[split:])
        self.literals = collections.defaultdict(set)
        self.windows = _windows(queries)
        created: set = set()
        for sql in queries:   # first: the column order of a table that an INSERT fills by position
            try:
                tree = sqlglot.parse_one(sql, read="postgres")
            except Exception:
                continue
            if isinstance(tree, exp.Insert) and isinstance(tree.this, exp.Table) and isinstance(tree.expression, exp.Select) \
                    and not any(isinstance(e, exp.Star) or e.alias_or_name == "*" for e in tree.expression.expressions):
                columns = self.tables.setdefault(self._key(tree.this), {})
                if not columns:
                    for i, e in enumerate(tree.expression.expressions):
                        name = e.alias_or_name.lower() or f"column{i + 1}"
                        columns[name if name not in columns else f"column{i + 1}"] = "text"
        for sql in queries:
            for name, literal in re.findall(r"""(\w+)"?\)?\s*(?:=|<>|!=|>=|<=|>|<|\bI?LIKE\b)\s*'([^']*)'""", sql, re.I):
                self.literals[name.lower()].add(literal.replace("%", "a"))
            for name, number in re.findall(r"""(\w+)"?\)?\s*(?:=|<>|!=|>=|<=|>|<)\s*(-?\d+(?:\.\d+)?)\b""", sql):
                self.literals[name.lower()].add(number)   # the values at a boundary the statement names
            for name, low, high in re.findall(r"""(\w+)"?\)?\s+(?:NOT\s+)?BETWEEN\s+'([^']*)'\s+AND\s+'([^']*)'""", sql, re.I):
                self.literals[name.lower()].update((low, high))
            for name, group in re.findall(r"""(\w+)"?\)?\s*=\s*ANY\s*\(\s*'\{([^}']*)\}'""", sql, re.I):
                self.literals[name.lower()].update(v.strip() for v in group.split(",") if v.strip())
            for name, group in re.findall(r"""(\w+)"?\)?\s+(?:NOT\s+)?IN\s*\(([^()]*)\)""", sql, re.I):
                self.literals[name.lower()].update(re.findall(r"'([^']*)'", group))
            try:
                tree = sqlglot.parse_one(sql, read="postgres")
            except Exception:
                continue
            ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
            if isinstance(tree, exp.Create) and tree.find(exp.Table) is not None:
                if isinstance(tree.find(exp.Table).this, exp.Identifier):
                    created.add(self._key(tree.find(exp.Table)))
            for table in tree.find_all(exp.Table):
                if isinstance(table.this, exp.Identifier) and table.name and table.name.lower() not in ctes:
                    if table.db.lower().startswith(("pg_", "information_schema")) or table.name.lower().startswith("pg_"):
                        continue
                    self.tables.setdefault(self._key(table), {})
            target = tree if isinstance(tree, (exp.Insert, exp.Update, exp.Delete, exp.Merge)) else None
            if target is not None and target.this is not None:
                table = target.this.this if isinstance(target.this, exp.Schema) else target.this
                if isinstance(table, exp.Table) and isinstance(table.this, exp.Identifier):
                    key = self._key(table)
                    self.written.add(key)
                    self.tables.setdefault(key, {})
                    if isinstance(target.this, exp.Schema):
                        for column in target.this.expressions:
                            self.tables[key].setdefault(column.name.lower(), "text")
            aliases = {t.alias_or_name.lower(): self._key(t) for t in tree.find_all(exp.Table) if isinstance(t.this, exp.Identifier)}
            for column in tree.find_all(exp.Column):
                home = aliases.get(column.table.lower())
                if home in self.tables and column.name and column.name != "*":
                    self.tables[home].setdefault(column.name.lower(), "text")
        for key in created:
            self.tables.pop(key, None)
        for key in list(self.tables):
            given = declared.get(key[1])
            if given:
                self.tables[key] = dict(given)
                self.fixed.add(key)

    @staticmethod
    def _key(table) -> tuple:
        def name(part):
            return part.name if part is not None and part.quoted else (part.name.lower() if part is not None else "")
        schema = name(table.args.get("db"))
        return "" if schema == "public" else schema, name(table.this)

    def ddl(self) -> list[str]:
        out = []
        for schema in sorted({s for s, _ in self.tables if s} | self.schemas):
            out.append(f"CREATE SCHEMA IF NOT EXISTS {_q(schema)}")
        for key, columns in self.tables.items():
            cols = ", ".join(f"{_q(c)} {t}" for c, t in columns.items())
            unique = "".join(f", UNIQUE ({', '.join(map(_q, u))})" for u in self.unique.get(key, []))
            unique += "".join(f", CONSTRAINT {_q(n)} UNIQUE ({', '.join(map(_q, u))})"
                              for n, u in self.named.get(key, {}).items())
            out.append(f"CREATE TABLE {_name(key)} ({cols}{unique})")
        for (name, arguments), kind in self.stubs.items():
            out.append(_stub(name, arguments, kind))
        return out


_STUB_TYPES = ["integer", "text", "boolean", "timestamp", "date", "numeric"]


_TABLE = "fwx_rows_of_"   # the made-up table behind a stand-in for a function used in FROM


def _calls(queries: list[str], name: str) -> collections.Counter:
    """The argument lists `name` is called with, spacing and case aside."""
    found = collections.Counter()
    for sql in queries:
        text = airflowsql._strip_comments(sql)
        for m in re.finditer(rf'(?i)(?<![\w."]){re.escape(name)}\s*\(', text.replace('"', "")):
            plain, depth, end = text.replace('"', ""), 1, m.end()
            while end < len(plain) and depth:
                depth += {"(": 1, ")": -1}.get(plain[end], 0)
                end += 1
            found[_normal(plain[m.end():end - 1])] += 1
    return found


def _changed_calls(old: list[str], new: list[str], names) -> list[str]:
    return sorted(n for n in names if _calls(old, n) != _calls(new, n))


_QUOTED = r"""('(?:[^']|'')*'|"[^"]*"|--[^\n]*|/\*.*?\*/|\$(\w*)\$.*?\$\2\$)"""


def _outside_quotes(sql: str, pattern: str, replace) -> str:
    """re.sub that leaves string literals, quoted names and comments as they are."""
    return re.sub(rf"(?s){_QUOTED}|{pattern}", lambda m: m[0] if m[1] else replace(m), sql)


def _pin_clock(sql: str) -> str:
    """The current time as one fixed value, so rows that carry it can be compared."""
    for pattern, literal in _CLOCK:
        sql = _outside_quotes(sql, f"(?i:{pattern})", lambda m, v=literal: v)
    return sql


# written for another database: its SQL does not run on Postgres, so the change can only be listed
# a written-out VALUES list of two or more (not a single placeholder that stands for whole rows)
_SHORT_ROW = re.compile(r"(?is)^\W*insert\s+into\s+[\w.\"]+\s*\([^()]*\)\s*values\s*\((?![^;]*\bfwx_)[^()]*,")
_OTHER_DATABASE = re.compile(r"(?i)\bselect\s+(distinct\s+)?top\s+\(?\d|\b(getdate|charindex|dateadd|datediff|try_cast|safe_cast|"
                             r"sysdatetime|read_parquet|read_csv_auto|read_json_auto|group_concat|ifnull|countif|uniqexact)\s*\(|\bcount\(\s*\)|\bexport\s+data\s+options\b|\bidentity\s*\(\s*\d|\bdouble\b(?!\s+precision)\s*[,)]|\bas\s+(signed|unsigned)\b|\bsysdate\b|\bqualify\b|`[\w.-]+`|\bfrom\s+\[\w+\]")

# a condition that is all one run-time value, such as WHERE {where_sql}
_WHOLE_CONDITION = re.compile(r"(?i)\b(where|and|or)\s+fwx_\w+\s*($|[);]|\b(and|or|group|order|limit)\b)")

_TYPED = {"boolean": "true", "json": "{}", "jsonb": "{}", "uuid": "00000000-0000-0000-0000-000000000001",
          "date": _NOW[:10], "time": "12:00", "interval": "1 day"}


def _typed_value(sql: str, message: str, position: int) -> str | None:
    """`sql` with the made-up '1' that Postgres rejected for its column's type replaced by a value of that type."""
    if 'malformed array literal: "1"' in message and position >= 1 and sql[position - 1:position + 2] == "'1'":
        return f"{sql[:position - 1]}'{{}}'{sql[position + 2:]}"
    if re.search(r'invalid input syntax for type (?:bigint|integer|smallint|numeric|double precision): "' + _NOW[:10] + '"', message) \
            and position >= 1 and sql[position - 1:position + 11] == f"'{_NOW[:10]}'":   # the name only sounded like a date
        return f"{sql[:position - 1]}'1'{sql[position + 11:]}"
    m = re.search(r'invalid input (?:syntax for (?:type )?|value for enum )([\w ]+?): "1"', message)
    if not m or position < 1 or sql[position - 1:position + 2] != "'1'":
        return None
    kind = m[1].strip()
    value = _TYPED.get(kind) or (_NOW if kind.startswith("timestamp") else None)
    return None if value is None else f"{sql[:position - 1]}'{value}'{sql[position + 2:]}"


def _runtime_value(name: str, names: list[str], sql: str) -> str:
    """A literal for a value the file fills in while it runs. Different names get different values, so an edit that
    swaps two of them shows."""
    place = names.index(name)
    words = name.removeprefix("fwx_")
    if re.search(r"geom|point|polygon", words) or re.search(
            rf"(?i)\bst_\w+\s*\((?:[^()']|'[^']*'(?:::\w+)?|\([^()]*\))*?\b{name}\b", sql):
        return f"'SRID=4326;POINT(-97.7{4 + place % 5} 30.2{7 + place % 3})'::geometry"
    cast = re.search(rf"(?i)\bcast\s*\(\s*{name}\s+as\s+(uuid|date|timestamp)|\b{name}\"?\s*\)?\s*::\s*(uuid|date|timestamp)", sql)
    against = re.search(rf"(?i)\b{name}\"?\s*\)?\s*(?:<=|>=|<>|!=|=|<|>)\s*'[^']*'\s*::\s*(date|timestamp)", sql)
    if against:   # compared with a moment in time, so it stands for one
        return f"'2024-01-0{5 + place % 4}'"
    if cast and (cast[1] or cast[2]).lower() == "uuid":
        return f"'00000000-0000-4000-8000-{place + 1:012d}'"
    if cast:
        return f"'2024-01-0{5 + place % 4}'"
    if re.search(r"(^|_)(yr|year)", words):
        return f"'{2024 - place % 3}'"
    if re.search(r"date|time|(^|_)(ds|ts|day|month|start|end|since|until|from|to|after|before|at)($|_)", words):
        return f"'2024-01-0{5 + place % 4}'"
    return f"'{place + 1}'"


def _fill(sql: str, name: str, literal: str) -> str | None:
    """`sql` with the run-time name replaced where it stands for a value, or None when it is also used as a name."""
    bare = sql.replace('"', "")
    if re.search(rf"(?i)(\bas\s+|\.){name}\b|\b{name}\s*[.(]|\binsert\s+into\s+[\w.]+\s*\([^)]*\b{name}\b", bare):
        return None
    out = _outside_quotes(sql, rf"(?<![\w.$]){name}(?![\w.(])", lambda m: literal)
    return out if out != sql else None


def _stub(name: str, arguments: str, kind: str) -> str:
    """A stand-in for a function that is not in the file: the same arguments always give the same value."""
    full = ".".join(_q(part) for part in name.split("."))
    arguments = re.sub(r"(\w+) => ", r'"\1" ', arguments)   # called with named arguments
    if kind.startswith(_TABLE):   # used in FROM: it returns the rows of its own made-up table, whatever it is given
        schema = name.rpartition(".")[0]
        table = _name((schema, kind))
        return (f"CREATE OR REPLACE FUNCTION {full}({arguments}) RETURNS SETOF {table} LANGUAGE sql "
                f"AS $fw$ SELECT * FROM {table} $fw$")
    count = len(arguments.split(",")) if arguments else 0
    joined = "concat_ws('|', " + ", ".join(f"${i + 1}::text" for i in range(count)) + ")" if count else "''"
    number = f"(abs(hashtext({joined})::bigint) % 3)::integer"
    value = {"integer": f"{number} + 1", "numeric": f"{number} + 1", "boolean": f"{number} > 0", "text": joined,
             "date": f"DATE '2024-01-04' + {number}", "timestamp": f"TIMESTAMP '2024-01-05' + {number} * INTERVAL '1 day'"}[kind]
    return f"CREATE OR REPLACE FUNCTION {full}({arguments}) RETURNS {kind} LANGUAGE sql AS $fw$ SELECT ({value})::{kind} $fw$"


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _name(key: tuple) -> str:
    return (_q(key[0]) + "." if key[0] else "") + _q(key[1])


class _Bench:
    def __init__(self, con, world: _World):
        self.con, self.world = con, world

    def _setup(self, cur, rows: dict):
        for sql in self.world.ddl():
            cur.execute(sql, prepare=False)
        for key, table in rows.items():
            if table and not self.world.tables[key]:   # no column is named, but its rows still count
                for _ in table:
                    cur.execute(f"INSERT INTO {_name(key)} DEFAULT VALUES")
            elif table:
                marks = ", ".join(["%s"] * len(self.world.tables[key]))
                cur.executemany(f"INSERT INTO {_name(key)} VALUES ({marks})", table)

    def run(self, queries: list[str], rows: dict):
        """("OK", returned rows, table contents) or ("ERR", exception, statements done, the failing statement)."""
        done, sql = 0, ""
        try:
            with self.con.cursor() as cur:
                self._setup(cur, rows)
                returned = []
                for sql in queries:
                    cur.execute(sql, prepare=True)   # extended protocol: one statement only
                    if cur.description:
                        returned.append((tuple(d[0] for d in cur.description), sorted(repr(tuple(r)) for r in cur.fetchall())))
                    done += 1
                state = {}
                for key in sorted(self.world.tables):   # a function may write a table that no statement names as target
                        cur.execute("SELECT to_regclass(%s) IS NOT NULL", (_name(key),))
                        if not cur.fetchone()[0]:   # dropped or renamed by these statements, or only made by the other side
                            continue
                        cur.execute(f"SELECT * FROM {_name(key)}")
                        state[_name(key)] = sorted(repr(tuple(r)) for r in cur.fetchall())
                cur.execute("SELECT n.nspname, c.relname, c.relkind::text FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                            "WHERE n.nspname NOT LIKE 'pg\\_%' AND n.nspname NOT IN ('information_schema', 'fw_marker') "
                            "AND c.relkind IN ('r', 'v', 'm') "
                            "AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.objid = c.oid AND d.deptype = 'e')")
                made = {(s, t) for s, t, kind in cur.fetchall()} - {(k[0] or "public", k[1]) for k in self.world.tables}
                for key in sorted(made):
                    cur.execute(f"SELECT * FROM {_name(key)}")
                    state["created " + _name(key)] = (tuple(d[0] for d in cur.description), sorted(repr(tuple(r)) for r in cur.fetchall()))
                return "OK", returned[-1:], state, returned
        except self.con.Error as exc:
            return "ERR", exc, done, sql
        finally:
            self.con.rollback()

    def learn(self, queries: list[str], deadline: float):
        """Change the table definitions until the statements run on empty tables, using Postgres's error messages."""
        seen: set = set()
        for _ in range(500):
            if time.monotonic() > deadline:
                raise _No("ran out of time learning the table definitions")
            got = self.run(queries, {})
            if got[0] == "OK":
                self._date_columns(queries)
                return
            if not self._repair(queries, got[1], got[2], got[3], seen):
                raise _No(f"Postgres could not run a changed statement: {_first_line(got[1])}")
        raise _No("could not learn the table definitions")

    def _date_columns(self, queries: list[str]):
        """A column read as a date (DATE(x), x::date) holds no other text, which empty tables do not show."""
        read = {m.lower() for q in queries
                for pair in re.findall(r"(?i)\bdate\s*\(\s*(?:\w+\.)?(\w+)\s*\)|\b(\w+)::(?:date|timestamp)\b|"
                                       r"\bcast\s*\(\s*(?:\w+\.)?(\w+)\s+as\s+(?:date|timestamp)\b", q)
                for m in pair if m}
        # likewise a column handed to a PostGIS function: text is cast to geometry only once there are rows
        shaped = {m.lower() for q in queries
                  for pair in re.findall(r"(?i)\bst_\w+\s*\(\s*(?:\w+\.)?(\w+)\s*[,)](?:\s*(?:\w+\.)?(\w+)\s*\))?", q)
                  for m in pair if m}
        zoned = _zoned(queries)
        for key, columns in self.world.tables.items():
            for name in [n for n in columns if n.lower() in zoned and key not in self.world.fixed]:
                before, columns[name] = columns[name], self.world.zone
                if self.run(queries, {})[0] != "OK":
                    columns[name] = before
            for name in [n for n, kind in columns.items() if kind == "text" and n.lower() in read | shaped]:
                if key not in self.world.fixed:
                    columns[name] = "geometry" if name.lower() in shaped else "timestamp"
                    if self.run(queries, {})[0] != "OK":
                        columns[name] = "text"

    def _repair(self, queries, error, done, sql, seen: set) -> bool:
        world = self.world
        code, message = error.sqlstate or "", _first_line(error)
        position = int(error.diag.statement_position or 0)

        def distance(word):
            word = word.removeprefix(_TABLE)
            return min([abs(m.start() - position) for m in re.finditer(rf"(?i)\b{re.escape(word)}\b", sql)] or [10 ** 6])

        if code in ("22P02", "22007") and sql in queries:
            typed = _typed_value(sql, message, position)
            if typed is not None:
                for i, other in enumerate(queries):
                    if other == sql:
                        queries[i] = typed
                return True
        if code == "3F000":
            m = re.search(r'schema "([^"]+)"', message)
            if m and m[1] not in world.schemas:
                world.schemas.add(m[1])
                return True
            return False
        if code == "42601" and "more expressions than target columns" in message:
            m = re.match(r'(?is)\W*insert\s+into\s+([\w."]+)', airflowsql._strip_comments(sql))
            if m:
                schema, _, table = m[1].replace('"', "").lower().rpartition(".")
                schema = "" if schema == "public" else schema
                columns = world.tables.get((schema, table))
                if columns is not None and (schema, table) not in world.fixed and len(columns) < 80:
                    columns[f"column{len(columns) + 1}"] = "text"
                    return True
            return False
        if code == "42601" and "more target columns than expressions" in message:
            m = re.match(r'(?is)\W*insert\s+into\s+[\w."]+\s*\(([^()]*)\)\s*select\s+\*\s+from\s+([\w."]+)',
                         airflowsql._strip_comments(sql))
            if not m:
                return False
            wanted = [c.strip().strip('"').lower() for c in m[1].split(",")]
            schema, _, table = m[2].replace('"', "").lower().rpartition(".")
            key = ("" if schema == "public" else schema, table)
            columns = world.tables.get(key)
            if columns is None or key in world.fixed or len(columns) >= len(wanted):
                return False
            for name in wanted:   # SELECT * gives the columns by position: they are named for where they go
                if len(columns) < len(wanted):
                    columns.setdefault(name, "text")
            return True
        if code == "42702":   # a learned column was given to two tables that are joined
            m = re.search(r'column reference "(\w+)" is ambiguous', message)
            if m:
                homes = [k for k in world.tables if k not in world.fixed and m[1] in world.tables[k]]
                if len(homes) > 1:
                    key = max(homes, key=lambda k: (distance(k[1]), list(world.tables).index(k)))
                    del world.tables[key][m[1]]
                    world.banned.add((key, m[1]))
                    return True
            return False
        if code == "42601" and 'at or near ":"' in message:   # :name parameters
            named = _outside_quotes(sql, r"(?<![:\w]):([A-Za-z_]\w*)", lambda m: "fwx_" + m[3].lower())
            if named != sql and sql in queries:
                world.names += [n for n in re.findall(r"\bfwx_\w+", named) if n not in world.names]
                queries[queries.index(sql)] = named
                return True
        if code == "42703" and (m := re.search(r'column "(fwx_\w+)" does not exist', message)) and m[1] in world.names \
                and sql in queries:
            literal = _runtime_value(m[1], world.names, sql)
            filled = _fill(sql, m[1], literal)
            if filled is not None:
                world.filled[m[1]] = literal
                queries[queries.index(sql)] = filled
                return True
        if code == "42883":
            m = re.match(r"(?:ERROR:\s*)?function ([\w.]+)\((.*)\) does not exist", message)
            if m and m[1] in world.both and "unknown" not in m[2] \
                    and not self._built_in(m[1].rpartition(".")[2]):
                key = (m[1], m[2])
                schema = m[1].rpartition(".")[0]
                if schema:
                    world.schemas.add(schema)
                if re.search(rf"(?i)\b(from|join)\s+{re.escape(m[1])}\s*\(", sql.replace('"', "")) and key not in world.stubs:
                    table = _TABLE + m[1].rpartition(".")[2]
                    world.tables.setdefault((schema, table), {})
                    world.stubs[key] = table
                    return True
                for kind in _STUB_TYPES:
                    world.stubs[key] = kind
                    got = self.run(queries, {})
                    if got[0] == "OK" or got[2] > done or _first_line(got[1]) != message:
                        state = repr((world.tables, world.stubs))
                        if state not in seen:
                            seen.add(state)
                            return True
                del world.stubs[key]
        if code == "42704" and (m := re.search(r'constraint "(\w+)" for table "(\w+)" does not exist', message)):
            wanted = re.search(r'(?is)insert\s+into\s+[\w."]+\s*\(([^()]*)\).*\bdo\s+update\s+set\b(.*)', sql)
            if not wanted:
                return False
            set_ = {c.lower() for c in re.findall(r'(\w+)"?\s*=(?!=)', wanted[2].split(" where ")[0])}
            keys = [c.strip().strip('"').lower() for c in wanted[1].split(",")]
            keys = [c for c in keys if c not in set_]   # the columns the update does not set are the ones that conflict
            for key in world.written:
                if key[1] == m[2] and keys and set(keys) <= set(world.tables.get(key, {})) \
                        and m[1] not in world.named.get(key, {}):
                    world.named.setdefault(key, {})[m[1]] = keys
                    return True
            return False
        if code == "42P01":   # a relation, or a staging table that is only dropped
            m = re.search(r'(?:relation|table) "([^"]+)" does not exist', message)
            if m:
                schema, _, table = m[1].rpartition(".")
                schema = "" if schema == "public" else schema
                if (schema, table) not in world.tables:
                    world.tables[(schema, table)] = {}
                    return True
            return False
        if code == "42703" and (m := re.search(r'column "(\w+)" referenced in foreign key constraint does not exist', message)):
            for schema, table in re.findall(rf'(?i)\breferences\s+(?:(\w+)\.)?(\w+)\s*\(\s*{m[1]}\b', sql):
                key = ("" if schema.lower() == "public" else schema.lower(), table.lower())
                columns = world.tables.get(key)
                if columns is not None and key not in world.fixed and m[1] not in columns:
                    columns[m[1]] = "integer"
                    world.unique.setdefault(key, []).append([m[1]])
                    return True
            return False
        if code == "42830" and (m := re.search(r'referenced table "(\w+)"', message)):
            for table, column in re.findall(r'(?i)\breferences\s+(?:\w+\.)?(\w+)\s*\(\s*(\w+)\s*\)', sql):
                for key, columns in world.tables.items():
                    names = [column.lower()]
                    if key[1] == table.lower() == m[1] and key not in world.fixed and column.lower() in columns \
                            and names not in world.unique.get(key, []):
                        world.unique.setdefault(key, []).append(names)
                        return True
            return False
        if code == "42703":
            m = re.search(r'column "?(?:(\w+)\.)?(\w+)"?(?: of relation "[^"]+")? does not exist', message)
            if not m:
                return False
            column = m[2]
            homes = [k for k in world.tables if k not in world.fixed and column not in world.tables[k]
                     and (k, column) not in world.banned]
            if not homes:
                return False
            home = min(homes, key=lambda k: (k[1] != (m[1] or ""), distance(k[1])))
            world.tables[home][column] = "text"
            return True
        if code == "42P10":
            m = re.search(r"(?is)on\s+conflict\s*\(([^)]*)\)", sql)
            if not m:
                return False
            columns = [c.strip().strip('"').lower() for c in m[1].split(",")]
            for key in world.written:
                if columns and set(columns) <= set(world.tables.get(key, {})) and columns not in world.unique.get(key, []):
                    world.unique.setdefault(key, []).append(columns)
                    return True
            return False
        if code in ("42883", "42804", "22P02", "22007", "22008", "42846", "42725", "42809", "42P18"):
            open_columns = [(k, c) for k, cols in world.tables.items() if k not in world.fixed for c in cols]
            open_columns.sort(key=lambda z: (z[1] not in message and not re.search(rf"(?i)\b{z[1]}\b", _line_of(error)), distance(z[1])))
            for key, column in open_columns[:8]:
                before = world.tables[key][column]
                for kind in _TYPES:
                    if kind == before:
                        continue
                    world.tables[key][column] = kind
                    got = self.run(queries, {})
                    state = repr(world.tables)
                    # a missing column or table is reported after the types, wherever it stands in the statement
                    if got[0] == "OK" or got[2] > done or (got[3] == sql and _first_line(got[1]) != message and state not in seen
                                                           and (got[1].sqlstate in ("42703", "42P01", "42P10", "42704")
                                                                or int(got[1].diag.statement_position or 0) >= position)):
                        seen.add(state)
                        return True
                world.tables[key][column] = before
        return False

    def _built_in(self, name: str) -> bool:
        try:
            with self.con.cursor() as cur:
                cur.execute("SELECT 1 FROM pg_proc WHERE proname = %s AND pronamespace = 'pg_catalog'::regnamespace LIMIT 1", (name,))
                return cur.fetchone() is not None
        finally:
            self.con.rollback()

    def rows(self, rng: random.Random, clean: bool) -> dict:
        out = {}
        for key, columns in self.world.tables.items():
            count = rng.choice([1, 2, 4, 8])
            table = []
            for i in range(count):
                row = []
                for column, kind in columns.items():
                    base = kind.split("(")[0].strip().lower()
                    pool = list(_POOL.get(base, _POOL["text"]))
                    if base == "text":
                        named = sorted(self.world.literals.get(column.lower(), ()))
                        pool += named
                        if self.world.folds:   # spacing and letter case are what these functions change
                            pool += ["", " ", " a ", "A"] + [v for n in named for v in (n.lower(), n.upper(), f" {n} ")]
                    elif base in ("integer", "numeric", "bigint", "double precision", "date", "timestamp"):
                        pool += [v for v in sorted(self.world.literals.get(column.lower(), ()))
                                 if re.fullmatch(r"-?\d+" if base in ("integer", "bigint") else r"[\d.:\- ]+", v)]
                    if base in ("date", "timestamp", "timestamptz"):
                        pool += _around(self.world.windows, base)
                    if not clean and rng.random() < .12:
                        row.append(None)
                    elif clean and column == "id" and base in ("integer", "bigint"):
                        row.append(str(i + 1))
                    else:
                        row.append(rng.choice(pool))
                if clean and columns and tuple(row) in table:
                    continue
                table.append(tuple(row))
            out[key] = table
        return out


def _first_line(error) -> str:
    return (str(error).strip().splitlines() or [type(error).__name__])[0][:200]


def _line_of(error) -> str:
    return next((line for line in str(error).splitlines() if line.startswith("LINE ")), "")


def _differs(bench, old, new, rows):
    a, b = bench.run(old, rows), bench.run(new, rows)
    if a[0] == "OK" and b[0] == "OK":
        return (a[1], a[2]) != (b[1], b[2]), a, b
    return None, a, b


def _every_read(got) -> tuple:
    return sorted(got[3], key=repr), got[2]


def _repeatable(bench, old, new, rows, part=lambda got: (got[1], got[2])) -> bool:
    """The same answers again with the input rows in reverse order: a difference that depends on row order is not one."""
    turned = {k: list(reversed(v)) for k, v in rows.items()}
    for queries in (old, new):
        a, b = bench.run(queries, rows), bench.run(queries, turned)
        if a[0] != "OK" or b[0] != "OK" or part(a) != part(b):
            return False
    return True


def _shrink(bench, old, new, rows, deadline):
    """Remove input rows while the difference stays."""
    shrunk = True
    while shrunk and time.monotonic() < deadline:
        shrunk = False
        for key in rows:
            i = 0
            while i < len(rows[key]) and time.monotonic() < deadline:
                smaller = dict(rows)
                smaller[key] = rows[key][:i] + rows[key][i + 1:]
                if _differs(bench, old, new, smaller)[0]:
                    rows, shrunk = smaller, True
                else:
                    i += 1
    return rows


def _witness(bench, rows, a, b) -> dict:
    def side(got):
        out = {name: value for name, value in got[2].items()}
        if got[1]:
            out["returned"] = got[1][0]
        return out

    left, right = side(a), side(b)
    keys = [k for k in dict.fromkeys([*left, *right]) if left.get(k) != right.get(k)]
    return {"input": {_name(k): {"columns": list(bench.world.tables[k]), "rows": [list(r) for r in v]} for k, v in rows.items()},
            "old": {k: left.get(k) for k in keys}, "new": {k: right.get(k) for k in keys}}


def _execute(con, old: list[str], new: list[str], declared: dict, seed: int, inputs: int, deadline: float,
             zone: str = "timestamp") -> tuple:
    world = _World(old + new, declared, len(old))
    world.zone = zone
    world.other_reads = False   # some query returns what none on the other side does, though the last ones agree
    bench = _Bench(con, world)
    for queries in (old, new):
        if queries:
            bench.learn(queries, deadline)
    if old:
        bench.learn(old, deadline)   # the new statements may have changed a type the old ones need
    ran = 0
    returned = unsteady = False
    rng = random.Random(seed)
    error = ""
    for i in range(inputs):
        if time.monotonic() > deadline:
            break
        clean = i < inputs * 2 // 3   # first look for a difference that needs no NULL and no repeated row
        rows = bench.rows(rng, clean)
        different, a, b = _differs(bench, old, new, rows)
        if different is None:
            failed = a if a[0] == "ERR" else b
            error = _first_line(failed[1])
            continue
        ran += 1
        if not returned:   # rows that were there before the statements ran show nothing about them
            untouched = bench.run([], rows)
            before = untouched[2] if untouched[0] == "OK" else {}
            returned = any(got[1] and got[1][0][1] or any(v and v != before.get(k) for k, v in got[2].items())
                           for got in (a, b))
        if not different and not world.other_reads and _every_read(a)[0] != _every_read(b)[0]:
            world.other_reads = _repeatable(bench, old, new, rows, _every_read)
        if different:
            if not _repeatable(bench, old, new, rows):
                unsteady = True
                continue
            rows = _shrink(bench, old, new, rows, deadline + 20)
            _, a, b = _differs(bench, old, new, rows)
            return _witness(bench, rows, a, b), ran, world, clean
    if not ran:
        raise _No(f"no generated input ran on both versions: {error}")
    if unsteady:
        raise _No("the old and new rows differ, but they also change between runs or with the order of the input rows "
                  "(the current time does this), so no verdict is given")
    if not returned:
        raise _No(f"the statements returned and changed no rows on any of {ran} inputs, so nothing was compared")
    return None, ran, world, True


def _written(con, queries: list[str], declared: dict, seed: int, deadline: float) -> tuple:
    """(witness, inputs tried): input rows and what one version's statements alone write or return on them."""
    world = _World(queries, declared, len(queries))
    bench = _Bench(con, world)
    bench.learn(queries, deadline)
    rng = random.Random(seed)
    for i in range(30):
        if time.monotonic() > deadline:
            break
        rows = bench.rows(rng, True)
        got, before = bench.run(queries, rows), bench.run([], rows)
        if got[0] != "OK" or before[0] != "OK":
            continue
        changed_tables = {k: v for k, v in got[2].items() if v != before[2].get(k)}
        if got[1] and got[1][0][1]:
            changed_tables["returned"] = got[1][0]
        if not changed_tables:
            continue
        return {"input": {_name(k): {"columns": list(world.tables[k]), "rows": [list(r) for r in v]} for k, v in rows.items()},
                "rows": changed_tables}, i + 1
    return None, 0


_TARGET = r"(?i)\b(?:insert\s+into|delete\s+from|truncate(?:\s+table)?|merge\s+into|create\s+table(?:\s+if\s+not\s+exists)?|update)\s+(?!set\b)([\w.\"]+)"


def _targets(queries: list[str]) -> set:
    """The tables the statements write or create."""
    return {m.replace('"', "").lower() for q in queries for m in re.findall(_TARGET, airflowsql._strip_comments(q))}


def _code(source: str) -> str:
    """The file without its comments and docstrings."""
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            node.value.value = ""
    return ast.unparse(tree).lower()


def _unread_writes(a: list[str], b: list[str], old_source: str, new_source: str) -> bool:
    """A table written on one side only, which the other file still names: it may write it in a form that is not read."""
    mine, theirs = _targets(a), _targets(b)
    for only, other in ((mine - theirs, new_source), (theirs - mine, old_source)):
        if not only:
            continue
        code = _code(other)
        for table in only:
            if "fwx_" in table or re.search(rf"(?<!\w){re.escape(table.rpartition('.')[2])}(?!\w)", code):
                return True
    return False


def _unpaired_reads(witness: dict, old: list[str], new: list[str]) -> bool:
    """Only the returned rows differ, and the two sides do not read back the same number of results, so which
    result answers which is not known."""
    if set(witness["old"]) != {"returned"}:
        return False
    reads = [sum(bool(re.match(r"(?is)\(*\s*(select|with)\b", airflowsql._strip_comments(q))) for q in side) for side in (old, new)]
    return reads[0] != reads[1] or (witness["old"]["returned"] is None) != (witness["new"]["returned"] is None)


def _schema_added(old: list[str], new: list[str]) -> str | None:
    """A table one version names with a schema and the other without: the search path may make them one table, while
    the test database has two."""
    def named(queries):
        return {("" if s == "public" else s, t) for s, t in (
            m.replace('"', "").lower().rpartition(".")[::2] for q in queries for m in re.findall(
                r"(?i)\b(?:from|join|into|update|table)\s+(?:if\s+(?:not\s+)?exists\s+)?([\w.\"]+)", airflowsql._strip_comments(q)))}
    a, b = named(old), named(new)
    for mine, theirs in ((a - b, b - a), (b - a, a - b)):
        for schema, table in mine:
            if not schema and any(s and t == table for s, t in theirs):
                return table
    return None


def _zoned(queries: list[str]) -> set:
    """Columns the statements move between time zones, which means one thing with a stored zone and another without."""
    return {m.lower() for q in queries for m in re.findall(r"(?i)\b(?!now\b)(\w+)\)?\s+at\s+time\s+zone\b", q)}


def _column_change(witness: dict, queries: list[str] = ()) -> str | None:
    """Set when the only difference is the column list of what is returned."""
    if set(witness["old"]) != {"returned"} or set(witness["new"]) != {"returned"}:
        return None
    old, new = witness["old"]["returned"], witness["new"]["returned"]
    if not old or not new or old[0] == new[0]:
        return None
    gone, came = [c for c in old[0] if c not in new[0]], [c for c in new[0] if c not in old[0]]
    text = " ".join(queries)

    def said(name: str) -> str:
        """A column the SQL gives no name gets one from the server (count for COUNT(*)), which differs by database."""
        if name == "?column?":
            return "an unnamed column"
        word = rf"(?i)(?<!\w){re.escape(name)}(?!\w)"
        if re.search(word + r"\s*\(", text) and not re.search(word + r"(?!\s*\()", text):
            return f"an unnamed {name}(...) column"
        return name

    gone, came = [said(c) for c in gone], [said(c) for c in came]
    parts = ([f"returned only by the old: {', '.join(gone)}"] if gone else []) \
        + ([f"returned only by the new: {', '.join(came)}"] if came else [])
    return "the columns returned changed (" + ("; ".join(parts) or "same names, new order") + ")"


def _definitions(folders: list, queries: list[str]) -> list[str]:
    """The function, type and domain definitions under `folders` that the queries use, directly or through each other."""
    found = pgsetup.read_setup(folders)
    wanted, words = [], set(re.findall(r"\w+", " ".join(queries).lower()))
    left = list(found)
    while True:
        more = [d for d in left if (m := pgsetup._DEFINES.match(d))
                and (m.group(1).lower() != "function" or m.group(2).replace('"', "").split(".")[-1].strip().lower() in words)]
        if not more:
            return wanted
        wanted += more
        left = [d for d in left if d not in more]
        words |= set(re.findall(r"\w+", " ".join(more).lower()))


def _project_tables(folders: list, queries: list[str]) -> dict:
    """Column types of the tables the queries name, from CREATE TABLE statements under the folders."""
    from fixwitness.pgverify import _declared_types
    refs = [((m[1] or "").rstrip(".").lower(), m[2].lower()) for q in queries
            for m in re.finditer(r'(?i)\b(?:from|join|into|update|table)\s+(\w+\.)?(\w+)', q.replace('"', ""))]
    found = {}
    for folder in folders:
        if Path(folder).is_dir():
            text = pgsetup.tables_for(folder, refs, ["public"])
            if text:
                try:
                    found.update(_declared_types(text))
                except Exception:
                    continue
    return found


def _without_sql_change(old_source: str, new_source: str, found: str, status: Result) -> Result:
    """`status`, or what the edit changes in how the tasks run when that can be named."""
    try:
        changes = airflowsql.run_changes(old_source, new_source)
    except (RecursionError, ValueError, KeyError):
        return status
    if not changes:
        return status
    named = "; ".join(changes[:4]) + (f"; and {len(changes) - 4} more" if len(changes) > 4 else "")
    return Result(SETTINGS, f"{found}, but the edit changes how the tasks run: {named}", changes=changes)


def _with_task_changes(old_source: str, new_source: str, result: Result) -> Result:
    """The rows say nothing about a task that was added, dropped or set up differently, so those are named too."""
    try:
        changes = airflowsql.run_changes(old_source, new_source)
    except (RecursionError, ValueError, KeyError):
        return result
    changes = [c for c in changes if not re.match(r"task \S+( \(in [^)]*\))? sql\b", c)]   # the statements compared
    if changes:
        named = "; ".join(changes[:4]) + (f"; and {len(changes) - 4} more" if len(changes) > 4 else "")
        result.detail += f". The rows do not cover how the tasks run, which also changes: {named}"
        result.changes = changes
    return result


def check(old_source: str, new_source: str, schema_text: str | None = None, setup: list[str] | None = None,
          seed: int = 0, inputs: int = 90, budget_s: float = 90.0) -> Result:
    try:
        old, new = airflowsql.statements(old_source), airflowsql.statements(new_source)
    except (SyntaxError, ValueError, RecursionError) as exc:
        return Result(UNVERIFIED, f"could not read a file as Python 3: {str(exc)[:160]}")
    if not old and not new:
        if _database_signs(old_source) or _database_signs(new_source):
            return _without_sql_change(
                old_source, new_source, "the SQL they run is not written in the files and was not compared",
                Result(UNVERIFIED, "no SQL was found in either file, but they seem to run SQL that is not written in "
                       "them (such as a .sql file, dbt, an ORM or pandas to_sql), which is not read"))
        return _without_sql_change(
            old_source, new_source, "no SQL was found in either file",
            Result(UNVERIFIED, "no SQL was found in either file, and nothing in them is seen to run any"))
    try:
        gone, came = changed(old, new)
    except _No as why:
        return Result(UNVERIFIED, str(why))
    gone, came, blurred = _filled_alike(gone, came, old, new)
    before, after = airflowsql.outside_sql(old_source), airflowsql.outside_sql(new_source)
    moved_out, moved_in = bool(gone and after - before), bool(came and before - after)
    if moved_out:
        gone = []
    if moved_in:
        came = []
    listed = dict(removed=[s.text for s in gone], added=[s.text for s in came],
                  assumed=sorted({a for s in gone + came for a in s.assumed}))
    if blurred or moved_out or moved_in:   # what is left cannot be compared without knowing what these stand for
        why = "parts of some statements are filled in while the file runs, so they may be the same as ones the other " \
              "file writes out" if blurred else \
              "one file takes SQL from a module or a file, which may hold the statements the other writes out"
        if not gone and not came:
            return _without_sql_change(old_source, new_source, why, Result(UNVERIFIED, why + "; no rows were compared"))
        return Result(STATEMENTS, why + "; those are not listed and no rows were compared", **listed)
    if not gone and not came:
        if airflowsql.unread_sql(old_source) != airflowsql.unread_sql(new_source):
            found = "the statements read from both files are the same, but other text that looks like SQL changed and " \
                    "was not read"
            return _without_sql_change(old_source, new_source, found, Result(UNVERIFIED, found))
        return _without_sql_change(
            old_source, new_source, "the SQL read from both files is the same",
            Result(UNVERIFIED, "the SQL read from both files is the same; this says nothing about the Python around it"))
    # how often a file writes a statement out does not say how often it runs it (two tasks may share one helper)
    gone, came = ([*{_normal(s.text): s for s in side}.values()] for side in (gone, came))
    every = gone + came
    for s in every:
        if _OUTSIDE.search(s.text):
            return Result(UNVERIFIED, f"line {s.line}: the statement calls a function whose result changes between runs, "
                          "or that acts outside the test database, so it was not run", **listed)

    def runnable(statements):
        return [_unwrap_copy(s.text) for s in statements
                if not _ROWLESS.match(airflowsql._strip_comments(s.text))
                and not re.match(r"(?is)^copy\b(?!\s*\()", airflowsql._strip_comments(s.text))]

    a, b = [_pin_clock(q) for q in runnable(gone)], [_pin_clock(q) for q in runnable(came)]
    a, b = [_tolerant_drop(q) for q in a], [_tolerant_drop(q) for q in b]
    if a + b != [_tolerant_drop(q) for q in runnable(gone) + runnable(came)]:
        listed["assumed"] = listed["assumed"] + [f"the current time fixed at {_NOW}"]
    unpinned = a + b
    a, b = [_pin_values(q) for q in a], [_pin_values(q) for q in b]
    if a + b != unpinned:
        listed["assumed"] = listed["assumed"] + ["random(), nextval() and new UUIDs each fixed at one value"]
    if any(_RANDOM.search(q) for q in a + b):
        line = next(s.line for s in every if _RANDOM.search(s.text))
        return Result(UNVERIFIED, f"line {line}: the statement calls a function whose result changes between runs, "
                      "or that acts outside the test database, so it was not run", **listed)
    others = len(every) - len(a) - len(b)
    if not a and not b:
        return Result(STATEMENTS, "the statements the file runs changed; none of them can be compared by its rows", **listed)
    unread = a + b
    a, b = [_stand_in_catalog(q) for q in a], [_stand_in_catalog(q) for q in b]
    catalog = a + b != unread
    if catalog:
        listed["assumed"] = listed["assumed"] + ["the database catalog (which tables and columns exist) given made-up rows"]
    if any(_OTHER_CATALOG.search(re.sub(r"'(?:[^']|'')*'", "''", q)) for q in a + b):
        return Result(UNVERIFIED, "a changed statement reads the database's own catalog, which the test database cannot stand in for", **listed)
    declared = {}
    if schema_text:
        from fixwitness.pgverify import _declared_types
        declared = _declared_types(schema_text)
    spatial = any(re.search(r"(?i)\bst_\w+\s*\(|\bgeometry\b|\bgeography\b", q) for q in a + b)
    definitions, note = [], ""
    if setup:
        definitions = _definitions(setup, a + b)
        declared = {**_project_tables(setup, a + b + definitions), **declared}
        spatial = spatial or any(re.search(r"(?i)\bst_\w+\s*\(|\bgeometry\b", d) for d in definitions)
    probes = [bool(side) and all(_PROBE.fullmatch(q) for q in side) for side in (a, b)]
    only = "statements are written in only one of the two files, so there is no pair to compare"
    if a and b and probes[0] != probes[1]:   # a connection check answers to no statement on the other side
        a, b = [] if probes[0] else a, [] if probes[1] else b
        only = "one side only checks the connection, so there is no pair to compare"
    originals = list(a), list(b)
    deadline = time.monotonic() + budget_s
    if not a or not b:   # the other side may run these in a way that is not read, such as a .sql file or a hook method
        side = "new" if b else "old"
        try:
            with pglocal.cluster(("postgis",) if spatial else ()) as con:
                if definitions:
                    pgsetup.install(con, definitions)
                    con.execute("SET statement_timeout TO '10s'")
                witness, ran = _written(con, a or b, declared, seed, deadline)
        except (pglocal.Unavailable, _No):
            witness, ran = None, 0
        if not witness:
            return Result(STATEMENTS, only, **listed)
        return Result(STATEMENTS, f"{only}; the rows the {side} ones write or return are shown",
                      witness={"input": witness["input"], side: witness["rows"]}, inputs=ran, **listed)
    try:
        with pglocal.cluster(("postgis",) if spatial else ()) as con:
            if definitions:
                note = pgsetup.install(con, definitions)
                con.execute("SET statement_timeout TO '10s'")
            witness, ran, world, clean = _execute(con, a, b, declared, seed, inputs, deadline)
            guessed = sorted(c for c in _zoned(a + b) if any(c in columns and key not in world.fixed
                                                             for key, columns in world.tables.items()))
            if witness and guessed:   # the difference has to hold whether or not the column stores a zone
                try:
                    confirmed = _execute(con, list(originals[0]), list(originals[1]), declared, seed, inputs,
                                         time.monotonic() + budget_s, zone="timestamptz")[0]
                except _No:
                    confirmed = None
                if not confirmed:
                    return Result(STATEMENTS, f"the rows differ only for one of the two types {', '.join(guessed)} could have "
                                  "(with or without a time zone); give the table definitions with --schema or --setup",
                                  **listed)
            if witness and any(_FILLED_LIMIT.search(q) for q in a + b):   # and with a batch that holds every row
                try:
                    unlimited = _execute(con, *([_FILLED_LIMIT.sub("LIMIT 1000000", q) for q in side] for side in originals),
                                         declared, seed, inputs, time.monotonic() + budget_s, zone="timestamp")[0]
                except _No:
                    unlimited = None
                if not unlimited:
                    return Result(STATEMENTS, "the rows differ only when the LIMIT that the file fills in at run time is "
                                  "small, so no difference is claimed", **listed)
                witness = unlimited
    except pglocal.Unavailable as why:
        return Result(UNVERIFIED, str(why), **listed)
    except _No as why:
        if m := _SEMANTIC.search(str(why)):
            return Result(STATEMENTS, f"Postgres rejects a changed statement as written ({m[0]}), so no rows were "
                          "compared", **listed)
        if "missing FROM-clause entry" in str(why) and any(q.lstrip().startswith("(") for q in a + b):
            return Result(STATEMENTS, "a changed piece of SQL is a subquery of a larger statement that is put together while "
                          "the file runs, so no rows were compared", **listed)
        if "more expressions than target columns" in str(why) and any(_RUNTIME_COLUMNS.match(q) for q in a + b):
            return Result(STATEMENTS, "a changed statement is put together while the file runs (such as a column list), so "
                          "it cannot be run and no rows were compared", **listed)
        bare = re.compile(r"(?is)\s*select\s+\*\s+from\s+[\w.\"]+\s*;?\s*")
        if "returned and changed no rows" in str(why) and all(bare.fullmatch(q) for q in a + b):
            return Result(STATEMENTS, "the statements read every column of tables whose columns are not known, so no rows "
                          "were compared (give the table definitions with --schema or --setup)", **listed)
        missing = re.search(r"function ([\w.]+)\(.*\) does not exist", str(why))
        if missing and _changed_calls(a, b, [missing[1]]):
            return Result(STATEMENTS, f"the edit changes how {missing[1]}() is called; its code is not in the file, so no "
                          "rows were compared (give it with --setup)", **listed)
        call = re.compile(r"(?is)^select\s+(\*\s+from\s+)?[\w.\"]+\s*\(.*\)\s*;?\s*$")
        if "does not exist" in str(why) and "function" in str(why) and all(call.match(airflowsql._strip_comments(q)) for q in a + b):
            return Result(STATEMENTS, "the file calls stored functions differently; their code is not in the file, "
                          "so no rows were compared (give them with --setup)", **listed)
        if "more target columns than expressions" in str(why) and any(_SHORT_ROW.match(q) for q in a + b):
            return Result(STATEMENTS, "a changed INSERT names more columns than it gives values, so it cannot run as "
                          "written and no rows were compared", **listed)
        if "syntax error at end of input" in str(why) and any(re.fullmatch(r"(?is)\s*insert\s+into\s*", q) for q in a + b):
            return Result(STATEMENTS, "a changed statement is put together while the file runs (such as a column list), so "
                          "it cannot be run and no rows were compared", **listed)
        if "cross-database references" in str(why) or any(_OTHER_DATABASE.search(q) for q in a + b):
            return Result(STATEMENTS, "the statements are written for a database other than Postgres (such as SQL Server or "
                          "BigQuery), so they cannot be run and no rows were compared", **listed)
        if any("fwx_join_" in q or _WHOLE_CONDITION.search(q) for q in a + b) or "syntax error" in str(why) and any(re.search(r"\bfwx_", q) for q in a + b):
            return Result(STATEMENTS, "a changed statement is put together while the file runs (such as a column list), so "
                          "it cannot be run and no rows were compared", **listed)
        return Result(UNVERIFIED, str(why), **listed)
    tables = {_name(k): dict(v) for k, v in world.tables.items()}
    notes = list(listed["assumed"]) + ([note] if note else [])
    if world.stubs:
        notes.append("stand-ins for functions that are not in the file: " + ", ".join(sorted({n for n, _ in world.stubs})))
    if any(k not in world.fixed for k in world.tables):
        notes.append("column types that were not given were inferred")
    if world.filled:
        notes.append("values the files fill in while they run were given: "
                     + ", ".join(f"{n.removeprefix('fwx_')}={v}" for n, v in sorted(world.filled.items())))
        used = [{n for q in side for n in world.filled if re.search(rf"(?i)\b{n}\b|:{n.removeprefix('fwx_')}\b", q)}
                for side in originals]
        if used[0] != used[1]:   # a made-up value for one name says nothing about what another name holds
            return Result(STATEMENTS, "the edit changes which run-time values the statements use, so their rows cannot be "
                          "compared", tables=tables, inputs=ran, removed=listed["removed"], added=listed["added"], assumed=notes)
    listed["assumed"] = notes
    unknown = _changed_calls(a, b, {n for n, _ in world.stubs})
    if unknown:   # what a stand-in gives for other arguments says nothing about what the real function does
        return Result(STATEMENTS, f"the edit changes how {', '.join(n + '()' for n in unknown)} is called; that code is not "
                      "in the file, so its rows cannot be compared (give it with --setup)", tables=tables, inputs=ran, **listed)
    stand_ins = [{n for q in side for n in re.findall(r"\bfwx_\w+", q)} for side in originals]
    if witness and stand_ins[0] != stand_ins[1]:   # e.g. '{ids}' on one side and a %s parameter on the other
        return Result(STATEMENTS, "the two versions fill a value in at run time in different ways, so their rows cannot be "
                      "compared", tables=tables, inputs=ran, **listed)
    extra = f" ({others} other changed statements were not run)" if others else ""
    if catalog and any(_RESHAPES.search(q) for q in a + b):
        # the real catalog follows the tables these statements make or drop; the made-up one does not
        return Result(STATEMENTS, "the statements read the database catalog and also change which tables exist, so their "
                      f"rows cannot be compared{extra}", tables=tables, inputs=ran, **listed)
    if witness and (table := _schema_added(a, b)):
        return Result(STATEMENTS, f"one version names the table {table} with a schema and the other without; they may be the "
                      f"same table, so this is not called a difference{extra}", tables=tables, inputs=ran, **listed)
    if witness and _unpaired_reads(witness, a, b):
        return Result(STATEMENTS, "one version reads back more results than the other and the tables end up the same, so "
                      f"their rows cannot be paired{extra}", witness=witness, tables=tables, inputs=ran, **listed)
    if witness and _unread_writes(a, b, old_source, new_source):
        # a write seen on one side only may be there on the other in a form that is not read, so no difference is claimed
        return Result(STATEMENTS, "one version writes a table that the other names but is not seen to write; it may do so in "
                      f"a way that is not read, so this is not called a difference{extra}",
                      witness=witness, tables=tables, inputs=ran, **listed)
    if witness:
        columns = _column_change(witness, a + b)
        star = any(_STAR.search(q) for q in a + b) and any(k not in world.fixed for k in world.tables)
        named = [n for side in ("old", "new") for n in witness[side].get("returned", ((), ()))[0]] if columns else []
        if columns and (star or any(n.startswith("fwx_") for n in named)):
            return Result(UNVERIFIED, "the column lists differ, but they depend on a SELECT * over a table whose columns are not "
                          "known, or on a value filled in at run time (give the table definitions with --schema or --setup)",
                          tables=tables, inputs=ran, **listed)
        how = "" if clean else " Seen only with NULLs or repeated rows in the input."
        what = columns or f"the old and new statements give different rows on the same input.{how}"
        return Result(DIFFERENT, f"{what}{extra}",
                      witness=witness, tables=tables, inputs=ran, **listed)
    if world.other_reads:
        return Result(STATEMENTS, "the tables and the last result are the same, but a query on one side returns what none "
                      f"on the other does; which query answers which is not known, so no difference is claimed{extra}",
                      tables=tables, inputs=ran, **listed)
    if _definitions_changed(listed["removed"], listed["added"]):
        return Result(STATEMENTS, "the edit changes how a table or index is defined, which rows do not show, so no claim is "
                      f"made{extra}", tables=tables, inputs=ran, **listed)
    if _replaced(a, b):
        return Result(STATEMENTS, "no generated row told the two apart, although the edit changes a value or a time zone "
                      f"written in the statements, so no claim is made{extra}", tables=tables, inputs=ran, **listed)
    return _with_task_changes(old_source, new_source, Result(
        NO_DIFFERENCE, f"no different rows on {ran} generated inputs; this does not prove the edit is harmless{extra}",
        tables=tables, inputs=ran, **listed))


def render(result: Result, limit: int = 12) -> str:
    lines = [f"fixwitness airflow [{result.status}]: {result.detail}"]
    if result.changes:
        lines.append("\nDifferences in how the tasks are set up:")
        lines += [f"  {c}" for c in result.changes[:limit * 3]]
    for title, statements in (("Written only in the old file", result.removed),
                              ("Written only in the new file", result.added)):
        if statements:
            lines.append(f"\n{title}:")
            for sql in statements[:limit]:
                text = " ".join(sql.split())
                lines.append("  " + (text if len(text) <= 200 else text[:197] + "..."))
    if result.witness:
        lines.append("\nInput rows:")
        for name, table in result.witness["input"].items():
            lines.append(f"  {name} ({', '.join(table['columns'])})")
            lines += [f"    {tuple(r)}" for r in table["rows"][:limit]] or ["    (empty)"]
        for side in ("old", "new"):
            if side not in result.witness:
                continue
            lines.append(f"\n{side.capitalize()} result:")
            for name, value in result.witness[side].items():
                rows = value[1] if isinstance(value, tuple) else value
                lines.append(f"  {name}:" + (" (not there)" if rows is None else " (no rows)" if not rows else ""))
                other = result.witness.get("new" if side == "old" else "old", {}).get(name)
                if isinstance(value, tuple) and isinstance(other, tuple) and value[0] != other[0]:
                    lines.append(f"    columns: {', '.join(value[0])}")
                lines += [f"    {r}" for r in (rows or [])[:limit]]
    if result.assumed:
        lines.append("\nAssumed: " + "; ".join(result.assumed))
    return "\n".join(lines)


def command(args) -> int:
    import json
    from pathlib import Path
    try:
        old = Path(args.old).read_text(encoding="utf-8", errors="replace")
        new = Path(args.new).read_text(encoding="utf-8", errors="replace")
        schema = Path(args.schema).read_text(encoding="utf-8") if args.schema else None
        for given in args.setup or []:
            if not Path(given).exists():
                raise FileNotFoundError(f"--setup: {given} does not exist")
    except OSError as exc:
        print(f"error: {exc}")
        return 2
    result = check(old, new, schema, args.setup, args.seed, budget_s=args.time_budget)
    print(json.dumps(result.as_dict(), indent=2, default=str) if args.json else render(result))
    return EXIT[result.status]
