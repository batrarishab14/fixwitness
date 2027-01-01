"""`fixwitness upgrade sqlserver --from 110 --to 160`: the same script under two database compatibility levels.

One throwaway SQL Server is started and holds two databases that differ only in COMPATIBILITY_LEVEL, so the
operating system, the collation and the server build are the same on both sides. The comparison is the one
`upgrade mysql` makes (mysqlupgrade.compare). A difference is also dropped when either side's answer changes with
the cardinality estimator or the degree of parallelism. This checks a change of level, not a server upgrade.
"""
from __future__ import annotations

import datetime as dt
import random
import re
from decimal import Decimal

from fixwitness import engineverify as ev
from fixwitness import mysqlupgrade as core
from fixwitness import serverdb, upgradevalues

LEVELS = (100, 110, 120, 130, 140, 150, 160)
_PLANS = ("LEGACY_CARDINALITY_ESTIMATION = ON", "MAXDOP = 1")
_RESET = ("LEGACY_CARDINALITY_ESTIMATION = OFF", "MAXDOP = 0")


class Side(serverdb.SqlServer):
    """A database at one compatibility level."""

    level = 160
    settings: tuple[str, ...] = _RESET

    def create_space(self):
        super().create_space()
        con = self.connect()
        cur = con.cursor()
        cur.execute(f"ALTER DATABASE CURRENT SET COMPATIBILITY_LEVEL = {int(self.level)}")
        con.close()

    def current_level(self) -> int:
        con = self.connect()
        cur = con.cursor()
        cur.execute("SELECT compatibility_level FROM sys.databases WHERE name = DB_NAME()")
        found = int(cur.fetchone()[0])
        con.close()
        return found

    def configure(self, settings: tuple[str, ...]) -> None:
        con = self.connect()
        cur = con.cursor()
        for setting in settings:
            cur.execute(f"ALTER DATABASE SCOPED CONFIGURATION SET {setting}")
        con.close()

    def columns(self, cur, table):
        """The columns a row can be given: computed columns and row versions are filled by the server."""
        cur.execute("SELECT name FROM sys.columns WHERE object_id = OBJECT_ID(%s) AND (is_computed = 1 OR "
                    "system_type_id = 189)", (self.quote(table),))
        filled = {r[0] for r in cur.fetchall()}
        return [c for c in super().columns(cur, table) if c[0] not in filled]


class Runner(ev.Runner):
    """Results as the server prints them, not rounded."""

    def _snapshot(self, cur, table):
        """The columns that were given values: a computed column may differ while the rows held are the same."""
        cols = [(c[0].lower(), c[1] + ("" if c[2] else " not null")) for c in self.engine.columns(cur, table)]
        cur.execute(f"SELECT {', '.join(self.engine.quote(c[0]) for c in cols)} FROM {self.engine.quote(table)}")
        return cols, self._rows(cur.fetchall())

    def _rows(self, rows) -> list:
        out = [tuple(ev.printed(v) for v in r) for r in rows]
        return out if self.ordered else sorted(out)


# -- values ----------------------------------------------------------------------------------------------------------
_FLOATS = ("0.14999999999999999", "-0.4175", "1.2", "2.675", "1.005", "0.1", "1E-18", "-0.5", "45000.123456",
           "12345678.012345678", "562949953421312.25", "3.5")
_DECIMALS = ("-1.15", "1.005", "0.125", "-0.5", "2.5", "180", "0.0000012345", "45000.123456", "12345678.0123456781",
             "1")
_FRACTIONS = ("00.000", "00.003", "00.007", "00.997", "00.470", "30.500")
_FINE = ("00.0000000", "00.0030000", "00.0033333", "00.0045000", "00.4999999", "59.9999999")
_TIMES = ("00:00", "12:00", "23:58", "13:05")
_DAYS = ("1899-12-30", "1899-12-31", "1900-01-01", "2024-03-05", "2011-05-12", "2024-12-31")
_WORDS = ("Ashcraft", "Pfister", "Tymczak", "Lloyd", "Schmidt", "Ashby", "😀", "a😀b", "𝔘nit", "Straße", "O'Brien")


def _fits(text: str, kind: str):
    """The number as a value the column can hold, or None."""
    value = Decimal(text)
    base = kind.split("(")[0]
    if base in ("money", "smallmoney"):
        return value.quantize(Decimal("0.0001"))
    size = re.search(r"\((\d+),(\d+)\)", kind)
    if base not in ("decimal", "numeric"):
        return value
    precision, scale = (int(size.group(1)), int(size.group(2))) if size else (18, 0)
    if value and value.adjusted() + 1 > precision - scale:
        return None
    return value.quantize(Decimal(1).scaleb(-scale)) if -value.as_tuple().exponent > scale else value


def _float(value) -> str:
    """A float as text with an exponent. Written as a plain literal it would pass through numeric on the way into the
    column, and the two levels convert that differently, so the two sides would not hold the same number."""
    return format(float(value), ".17e")


# names that share a sound under one set of SOUNDEX rules and not the other: H, W, silent and doubled consonants
_SURNAMES = ("Ashcraft", "Ashcroft", "Askraft", "Schmidt", "Smith", "Smidt", "Schwartz", "Swartz", "Pfister", "Fister",
             "Lloyd", "Loyd", "Tymczak", "Jackson", "Jaxon", "Bowers", "Burrows")
# fractions that a float column and a decimal column can both hold, so that rows compare as equal on one side
_SHARED = ("0.1", "0.2", "0.3", "0.5", "0.7")


def _moments(script: str, base: str) -> list[str]:
    """Dates and times as text, which keeps the digits that a datetime object would drop."""
    written = []
    for year, month, day in re.findall(r"'(\d{4})-?(\d\d)-?(\d\d)", script):
        try:
            first = dt.date(int(year), int(month), int(day))
            written += [first.isoformat(), (first + dt.timedelta(days=1)).isoformat()]
        except (ValueError, OverflowError):
            pass
    days = list(dict.fromkeys(written[:6] + list(_DAYS)))
    if base == "date":
        return days
    if base == "smalldatetime":
        return [f"{d}T{t}:00" for d in days for t in _TIMES if d >= "1900"]
    fine = base in ("datetime2", "time", "datetimeoffset")
    seconds = _FINE if fine else _FRACTIONS
    if base == "time":
        return [f"{t}:{s}" for t in _TIMES for s in seconds]
    return [f"{d}T{_TIMES[n % len(_TIMES)]}:{s}" for n, d in enumerate(days * 2) for s in (seconds[n % 6],)] + \
           [f"{d}T12:00:00.000" for d in days[:3]]


def _xml(script: str, text: str) -> str:
    """A document holding every element the script's paths name, each leaf with this text."""
    tree: dict = {}
    for path in re.findall(r"'[^'\n]*?(/[A-Za-z_][^'\n]*)'", script):
        node = tree
        for step in re.findall(r"/([A-Za-z_]\w*)", path):
            node = node.setdefault(step, {})

    def element(name, children):
        inner = "".join(element(n, c) for n, c in children.items()) if children else text
        return f"<{name}>{inner}</{name}>"

    return "".join(element(n, c) for n, c in list(tree.items())[:1]) or element("a", {})


def pool(kind: str, script: str, dialect: str, column: str = "") -> list:
    """The values to try in a column of this type."""
    base = kind.lower().split("(")[0].strip()
    numbers = upgradevalues.literals(script)[1]
    if base in ("float", "real"):
        return [_float(v) for v in _SHARED + _FLOATS + tuple(str(n) for n in numbers)]
    if base in ("decimal", "numeric", "money", "smallmoney"):
        found = [_fits(v, kind.lower()) for v in _SHARED + _DECIMALS + tuple(str(n) for n in numbers)]
        return list(dict.fromkeys(v for v in found if v is not None))
    if base in ("date", "datetime", "datetime2", "smalldatetime", "time", "datetimeoffset"):
        return _moments(script, base)
    if base == "xml":
        return [_xml(script, t) for t in ("abc", "😀b", "a😀", "𝔘nit", "")]
    if "char" in base or "text" in base:
        if re.search(r"(?i)\b(soundex|difference)\s*\(", script):
            return list(_SURNAMES)
        return list(_WORDS) + upgradevalues.pool("varchar", script, "mysql")
    if base == "bit":
        return [0, 1]
    if base == "uniqueidentifier":
        return [f"00000000-0000-0000-0000-00000000000{n}" for n in (1, 2, 3)]
    return upgradevalues.pool(base, script, "tsql", column)


class Values(ev.Values):
    """Values for the SQL Server types, with the fractions and halves that conversions round."""

    def __init__(self, old, new, dialect, seed):
        super().__init__(old, new, dialect, seed)
        self.script = old

    def close(self, base: str) -> str:
        """A moment within seconds of the others, so that a difference between two columns does not overflow."""
        day = _moments(self.script, "date")[0]
        if base == "smalldatetime":
            return f"{day}T10:0{self.rnd.randrange(4)}:00"
        seconds = _FINE if base in ("datetime2", "datetimeoffset") else _FRACTIONS
        return f"{day}T10:00:0{self.rnd.randrange(4)}.{self.rnd.choice(seconds).split('.')[1]}"

    def make(self, column, kind, nullable, length):
        rnd = self.rnd
        base = kind.split("(")[0].strip()
        temporal = base in ("date", "datetime", "datetime2", "smalldatetime", "time", "datetimeoffset")
        textual = "char" in base or "text" in base
        exact = base in ("decimal", "numeric", "money", "smallmoney")
        special = temporal or base in ("xml", "float", "real", "uniqueidentifier", "bit") or exact
        if not special and not (textual and not self.wanted.get(self.groups.get(column.lower(), column.lower()))
                                and (rnd.random() < 0.3 or re.search(r"(?i)\b(soundex|difference)\s*\(",
                                                                     self.script))):
            value = super().make(column, kind, nullable, length)
            return max(value, 0) if base == "tinyint" and value is not None else value
        if nullable and rnd.random() < (0.02 if self.dense else self.nulls):
            return None
        if textual:
            value = rnd.choice(_SURNAMES if re.search(r"(?i)\b(soundex|difference)\s*\(", self.script) else _WORDS)
            return value[: length if length and length > 0 else None]
        if temporal and base not in ("date", "time") and self.dense:
            return self.close(base)
        wanted = self.wanted.get(self.groups.get(column.lower(), column.lower()), [])
        if wanted and not temporal and rnd.random() < 0.6:
            value = rnd.choice(wanted)
            if not isinstance(value, str):
                fitted = _fits(str(value), kind.lower())
                if fitted is not None:
                    return _float(fitted) if base in ("float", "real") else fitted
        if (exact or base in ("float", "real")) and rnd.random() < 0.4:      # equal values in two columns
            fitted = _fits(rnd.choice(_SHARED), kind.lower())
            if fitted is not None:
                return _float(fitted) if base in ("float", "real") else fitted
        values = pool(kind, self.script, "tsql", column)
        return rnd.choice(values) if values else super().make(column, kind, nullable, length)


# -- the comparison ---------------------------------------------------------------------------------------------------
def _literal(value) -> str:
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, str) and not value.isascii():
        return "N'" + value.replace("'", "''") + "'"
    return ev._literal(value, "sqlserver")


class Flavor(core.Flavor):
    name = "compatibility level"
    dialect = "tsql"
    caveat = "This does not show the change is safe: the rows that break may not have been generated"
    pool = staticmethod(pool)
    schema = ""

    def split(self, script):
        return ev.split_script(script, "sqlserver")

    def create(self, runner, schema_text, script, version):
        self.schema = schema_text
        bare = ev._NOISE.sub(" ", script)
        runner.temporary = list(dict.fromkeys(re.findall(r"(?i)(?:\binto|\btable)\s+(#\w+)", bare)))
        runner.fresh = bool(re.search(r"(?i)\b(create|alter|drop)\s+(?!table\s+#)", bare))
        # rows are given every column's value, so an identity column is a plain one here
        plain = re.sub(r"(?i)\bidentity\b(\s*\(\s*-?\d+\s*,\s*-?\d+\s*\))?", " ", schema_text)
        runner.create(ev.split_script(plain, "sqlserver"), ev._creates(script))
        if runner.failed:
            raise core._Stop("NEEDS_SCHEMA", f"a table in --schema cannot be created at compatibility level "
                                             f"{version}: {runner.failed[0]}")

    def keys(self, runner):
        con = runner.engine.connect()
        cur = con.cursor()
        keys = {}
        for table, cols in runner.tables.items():
            names = [c[0] for c in cols]
            cur.execute("SELECT i.index_id, c.name FROM sys.indexes i JOIN sys.index_columns x ON x.object_id = "
                        "i.object_id AND x.index_id = i.index_id AND x.is_included_column = 0 JOIN sys.columns c ON "
                        "c.object_id = x.object_id AND c.column_id = x.column_id WHERE i.is_unique = 1 AND "
                        "i.object_id = OBJECT_ID(%s)", (runner.engine.quote(table),))
            grouped: dict = {}
            for index, column in cur.fetchall():
                if column in names:
                    grouped.setdefault(index, []).append(names.index(column))
            keys[table] = list(grouped.values())
        con.close()
        return keys

    def order_shape(self, script):
        import sqlglot
        from sqlglot import exp
        try:
            tree = [t for t in sqlglot.parse(script, read="tsql") if isinstance(t, exp.Query)][-1]
        except Exception:
            return ([] if re.search(r"(?i)\border\s+by\b", ev._NOISE.sub(" ", script)) else None), False
        order = tree.args.get("order")
        if order is None:
            return None, False                      # SQL Server never promised an order without ORDER BY
        names = []
        for item in order.expressions:
            key = item.this
            if isinstance(key, exp.Literal) and not key.is_string and 0 < int(key.this) <= len(tree.selects):
                names.append(tree.selects[int(key.this) - 1].alias_or_name.lower())
            elif isinstance(key, exp.Column):
                names.append(key.name.lower())
        return [n for n in names if n], False

    def version(self, runner):
        return (runner.engine.level,)

    def values(self, script, seed, runner):
        values = Values(script, script, "tsql", seed)
        for column, wanted in ev.column_hints(self.schema)[0].items():       # CHECK constraints name values too
            values.wanted.setdefault(column, []).extend(wanted)
        return values

    def steady(self, runners, pair, data, result):
        held = core._held(runners[0], data)
        if held is None or held != core._held(runners[1], data):    # a difference in what was loaded proves nothing
            return False
        try:
            for setting in _PLANS:
                for runner in runners:
                    runner.engine.configure((setting,))
                    runner.engine.settings = (setting,)
                if pair(data) != result:
                    return False
            return True
        finally:
            for runner in runners:
                runner.engine.configure(_RESET)
                runner.engine.settings = _RESET

    def repro(self, runner, data, script, schema_text, before, after):
        lines = [f"-- fixwitness: run in an empty database with compatibility level {before}, then {after}:",
                 f"--   ALTER DATABASE CURRENT SET COMPATIBILITY_LEVEL = {before};", schema_text.strip(), "GO"]
        for table, cols in runner.tables.items():
            names = ", ".join(runner.engine.quote(c[0]) for c in cols)
            for row in data.get(table, []):
                lines.append(f"INSERT INTO {runner.engine.quote(table)} ({names}) "
                             f"VALUES ({', '.join(_literal(v) for v in row)});")
        return "\n".join(lines + ["GO", script.strip(), ""])


def check(script: str, schema_text: str, before: int, after: int, max_inputs: int = 40, seed: int = 1337,
          url: str | None = None) -> dict:
    """Start one server, make a database per level, compare, remove it. A server given by URL must be throwaway."""
    if before not in LEVELS or after not in LEVELS or before == after:
        return ev._result("error", "UNSURE", f"nothing was run: give two different levels out of "
                                             f"{', '.join(map(str, LEVELS))}")
    try:
        ev.check_text(script, "sqlserver")
        refused = ev._REFUSED.search(ev._NOISE.sub(" ", schema_text))
        if refused:
            raise ev.Refused(f"--schema holds {refused.group(0).upper()}, which is not run")
        first_cls, second_cls = (type(f"Level{n}", (Side,), {"level": n}) for n in (before, after))
        with serverdb.server("sqlserver", url, cls=first_cls) as first:
            host = url or f"sqlserver://{first.user}:{first.password}@{first.host}:{first.port}"
            with serverdb.server("sqlserver", host, cls=second_cls) as second:
                for engine in (first, second):
                    if engine.current_level() != engine.level:
                        raise serverdb.Unavailable(f"the server did not take compatibility level {engine.level}")
                return core.compare(Runner(first, True), Runner(second, True), script, schema_text, str(before),
                                    str(after), max_inputs, seed, flavor=Flavor())
    except ev.Refused as exc:
        return ev._result("unverified", "UNSURE", f"nothing was run: {exc}")
    except core._Stop as stop:
        return ev._result("unverified", stop.status, stop.detail)
    except serverdb.Unavailable as exc:
        return ev._result("error", "UNSURE", f"nothing was run: {exc}")


def render(res: dict, before: int, after: int) -> str:
    return core.render(res, before, after, "sqlserver", "compatibility level")
