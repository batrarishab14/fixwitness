"""SQL and dbt models: load tables, run a query, write the result as CSV.

fixwitness checks a SQL change the same way it checks a script: it runs the original query and
the changed query on the same generated tables and compares the results. A case is one set of
tables, stored as a small JSON "bundle":

    {"fixwitness_tables": 1,
     "types":  {"orders": {"id": "integer", "amount": "number", "day": "date", "note": "text"}},
     "tables": {"orders": "id,amount,day,note\\n1,12.50,2026-01-02,x\\n"}}

Column types come from the user's sample tables, so every case is loaded with the same schema.
An empty cell is loaded as NULL. A value that does not fit its column's type (for example
"1,250" in a numeric column) fails the load, as a warehouse would reject it, and the case is
reported as "not comparable".

Engines: DuckDB when it is installed (`pip install duckdb`), else SQLite from the standard
library. Both sides of a check always use the same engine.

dbt models: `{{ ref('x') }}` and `{{ source('s', 'x') }}` become table `x`, and `{{ config(...) }}`
is removed. Models that use other Jinja (macros, `{% if %}`, `{{ this }}`) are refused with a
clear message; compile them with `dbt compile` and check the compiled SQL instead.

Pipelines: when QUERY is a folder, every .sql file in it is a model named after the file. Models
run in dependency order (from ref() and from the tables named after FROM and JOIN), each as
CREATE TABLE <model> AS <query>, and every model's result is written to one "outputs" bundle:

    {"fixwitness_outputs": 1, "outputs": {"stg_orders": "<csv>", "revenue": "<csv>"}}

Warehouse dialects: with a dialect (snowflake, bigquery, databricks, ...), each query is
translated to the local engine's SQL with sqlglot (pip install sqlglot) before it runs.

Run as: python -m fixwitness.sqlrun [--engine auto|duckdb|sqlite] [--dialect D] [--outputs a,b] [--ordered] QUERY INPUT OUTPUT
"""

from __future__ import annotations

import csv
import importlib.util
import datetime as _dt
import decimal
import io
import sys
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

BUNDLE_KEY = "fixwitness_tables"
OUTPUTS_KEY = "fixwitness_outputs"
_NUMBER = re.compile(r"\s*[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?\s*")
_INTEGER = re.compile(r"\s*[+-]?\d+\s*")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
# A timestamp as warehouses and dbt seeds write it: 2020-06-23 03:58:57, 2020-06-23T3:58:57.426Z, ...
_TIMESTAMP = re.compile(r"(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2})(?:\.(\d{1,9}))?)?)?"
                        r"\s*(Z|UTC|[+-]\d{2}(?::?\d{2})?)?", re.I)
_DATE_ONLY = re.compile(r"\d{4}-\d{2}-\d{2}")
_BOOLEANS = {"true": True, "t": True, "1": True, "false": False, "f": False, "0": False}
TYPES_FILE = "fixwitness_types.json"  # dbt: the exact column types dbt gave each seed
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")

_REF = re.compile(r"\{\{\s*ref\(\s*(['\"])([^'\"]+)\1\s*(?:,\s*(['\"])([^'\"]+)\3\s*)?(?:,\s*v(?:ersion)?\s*=\s*[^)]*)?\)\s*\}\}")
_SOURCE = re.compile(r"\{\{\s*source\(\s*(['\"])([^'\"]+)\1\s*,\s*(['\"])([^'\"]+)\3\s*\)\s*\}\}")
_CONFIG = re.compile(r"\{\{\s*config\(.*?\)\s*\}\}", re.DOTALL)
_JINJA_COMMENT = re.compile(r"\{#.*?#\}", re.DOTALL)


class SqlError(ValueError):
    pass


# ---------------------------------------------------------------- bundles

def make_bundle(tables: dict[str, bytes], types: dict[str, dict[str, str]]) -> bytes:
    body = {BUNDLE_KEY: 1, "types": types,
            "tables": {name: data.decode("utf-8-sig") for name, data in tables.items()}}
    return json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")


def lazy_bundle(tables: dict[str, bytes], table: str, data: bytes, types: dict[str, dict[str, str]]):
    """make_bundle({**tables, table: data}, types), built only when called: the cases share one
    `tables` and each keeps only the table it changed."""
    return lambda: make_bundle({**tables, table: data}, types)


def read_bundle(data: bytes) -> tuple[dict[str, str], dict[str, dict[str, str]]]:
    try:
        body = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SqlError(f"input is not a fixwitness table bundle: {exc}") from exc
    if not isinstance(body, dict) or body.get(BUNDLE_KEY) != 1:
        raise SqlError("input is not a fixwitness table bundle")
    return body["tables"], body.get("types", {})


def is_bundle(data: bytes | None) -> bool:
    return bool(data) and data.lstrip()[:1] == b"{" and BUNDLE_KEY.encode() in data[:200]


def make_outputs(outputs: dict[str, bytes]) -> bytes:
    body = {OUTPUTS_KEY: 1, "outputs": {k: v.decode("utf-8") for k, v in outputs.items()}}
    return json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")


def read_outputs(data: bytes | None) -> dict[str, bytes] | None:
    """The named outputs of a pipeline run, or None if `data` is a single output."""
    if not data or data.lstrip()[:1] != b"{" or OUTPUTS_KEY.encode() not in data[:200]:
        return None
    try:
        body = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(body, dict) or body.get(OUTPUTS_KEY) != 1:
        return None
    return {k: v.encode("utf-8") for k, v in body.get("outputs", {}).items()}


# ---------------------------------------------------------------- dbt

def render_dbt(sql: str) -> str:
    """Resolve ref/source/config in a single dbt model; refuse anything else."""
    out = _JINJA_COMMENT.sub("", sql)
    out = _CONFIG.sub("", out)
    out = _REF.sub(lambda m: m.group(4) or m.group(2), out)
    out = _SOURCE.sub(lambda m: m.group(4), out)
    if "{{" in out or "{%" in out:
        snippet = out[out.find("{") : out.find("{") + 60].splitlines()[0]
        raise SqlError("the model uses dbt features fixwitness can't render yet "
                       f"(near '{snippet}'): only ref(), source() and config() are supported. "
                       "Run `dbt compile` and check the compiled SQL instead.")
    return out


def strip_sql(sql: str) -> str:
    sql = sql.strip()
    while sql.endswith(";"):
        sql = sql[:-1].rstrip()
    return sql


def shift_unnest_offsets(tree, schema: dict | None = None) -> bool:
    """BigQuery `UNNEST(arr) AS x WITH OFFSET AS o` counts from 0; the DuckDB translation (WITH ORDINALITY) counts from 1.
    Rewrite the tree in place so every use of `o` reads `(ordinality - 1)`. Returns False and leaves the tree as it was
    when that cannot be done safely (the offset name is also a table column, a select alias or another UNNEST's offset,
    or it is used with a qualifier), so the caller keeps the construct gated."""
    from sqlglot import exp
    unnests = [u for u in tree.find_all(exp.Unnest) if u.args.get("offset")]
    if not unnests:
        return True
    cols = {c.lower() for t in (schema or {}).values() for c in t}
    plan = []
    names = [u.args["offset"].name.lower() for u in unnests]
    for u, name in zip(unnests, names):
        sel = u.find_ancestor(exp.Select)
        if sel is None or names.count(name) != 1 or name in cols:
            return False
        if any(isinstance(e, exp.Alias) and e.alias.lower() == name for e in sel.find_all(exp.Alias)):
            return False
        uses = [c for c in sel.find_all(exp.Column) if c.name.lower() == name]
        if any(c.table for c in uses):
            return False
        plan.append((u, name, uses))
    for u, name, uses in plan:
        internal = f"__fw_off_{name}"
        u.set("offset", exp.to_identifier(internal))
        for c in uses:
            repl = exp.Paren(this=exp.Sub(this=exp.column(internal), expression=exp.Literal.number(1)))
            if isinstance(c.parent, exp.Select) and c.arg_key == "expressions":
                repl = exp.Alias(this=repl, alias=exp.to_identifier(name))
            c.replace(repl)
    return True


def spread_unaliased_unnest(tree, schema: dict | None) -> None:
    """BigQuery `FROM UNNEST(params)` over an array of structs exposes the struct's fields as columns. DuckDB gives
    one struct column, so there the array is spread in a subquery."""
    from sqlglot import exp
    arrays = {c.lower() for t in (schema or {}).values() for c, kind in t.items()
              if str(kind).startswith("nested:STRUCT") and str(kind).endswith("[]")}
    for u in list(tree.find_all(exp.Unnest)):
        items = u.expressions
        if u.args.get("alias") or u.args.get("offset") or not isinstance(u.parent, exp.From) or len(items) != 1:
            continue
        if isinstance(items[0], exp.Column) and items[0].name.lower() in arrays:
            spread = exp.Var(this=f"UNNEST({items[0].sql(dialect='duckdb')}, max_depth := 2)")
            u.replace(exp.Subquery(this=exp.Select(expressions=[spread])))


def translate(sql: str, dialect: str | None, engine: str, tables: set[str] | None = None,
              schema: dict | None = None, notes: list | None = None) -> str:
    """Translate one statement from a warehouse dialect to the local engine's SQL.

    Names qualified with a database or schema (analytics.raw.orders, `project.dataset.orders`)
    are reduced to the table name when that name is one of the loaded tables or models.
    """
    if not dialect or engine == "warehouse":  # in the warehouse, the SQL runs as written
        return sql
    try:
        import sqlglot
        from sqlglot import exp
    except ImportError as exc:
        raise SqlError("--dialect needs sqlglot (pip install sqlglot)") from exc
    try:
        trees = [t for t in sqlglot.parse(sql, read=dialect) if t is not None]
    except Exception as exc:
        raise SqlError(f"could not parse the query as {dialect} SQL: {exc}") from exc
    if len(trees) != 1:
        raise SqlError(f"expected one SQL statement, found {len(trees)}")
    tree = trees[0]
    known = {t.lower(): t for t in (tables or ())}
    ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    for table in tree.find_all(exp.Table):
        name = table.name.lower()
        if name in known and name not in ctes:
            table.set("catalog", None)
            table.set("db", None)
            table.set("this", exp.to_identifier(known[name]))
    if dialect == "bigquery" and engine != "warehouse":
        shift_unnest_offsets(tree, schema)
        spread_unaliased_unnest(tree, schema)
        if engine == "duckdb":
            from fixwitness.bqexact import emulate
            tree = emulate(tree)
    if schema and engine != "warehouse":
        from fixwitness.semantics import adjust
        tree, found = adjust(tree, dialect, schema)
        if notes is not None:
            notes.extend(n for n in found if n not in notes)
    try:
        return tree.sql(dialect=engine)
    except Exception as exc:
        raise SqlError(f"could not translate the query from {dialect} to {engine} SQL: {exc}") from exc


def prepare(sql: str, dbt: str, dialect: str | None, engine: str, tables: set[str] | None = None,
            schema: dict | None = None, notes: list | None = None) -> str:
    if dbt == "on" or (dbt == "auto" and "{{" in sql):
        sql = render_dbt(sql)
    return translate(strip_sql(sql), dialect, engine, tables, schema, notes)


# ---------------------------------------------------------------- pipelines

_COMMENTS = re.compile(r"--[^\n]*|/\*.*?\*/", re.DOTALL)
_STRINGS = re.compile(r"'(?:[^']|'')*'")
_FROM_JOIN = re.compile(r"\b(?:from|join)\s+((?:\"[^\"]+\"|[A-Za-z_][\w$]*)(?:\s*\.\s*(?:\"[^\"]+\"|[A-Za-z_][\w$]*))*)",
                        re.IGNORECASE)


def find_models(root: Path) -> dict[str, Path]:
    models: dict[str, Path] = {}
    for p in sorted(root.rglob("*.sql")):
        if p.stem in models:
            raise SqlError(f"two models are named {p.stem}: {models[p.stem]} and {p}")
        models[p.stem] = p
    if not models:
        raise SqlError(f"no .sql models in {root}")
    return models


def dependencies(raw: str, names: set[str], own: str) -> set[str]:
    """Models a model reads: its ref() calls and the tables named after FROM and JOIN."""
    refs = {m.group(4) or m.group(2) for m in _REF.finditer(raw)}
    text = _STRINGS.sub("''", _COMMENTS.sub(" ", _CONFIG.sub("", _REF.sub(" ", raw))))
    tables = set()
    for m in _FROM_JOIN.finditer(text):
        last = re.split(r"\s*\.\s*", m.group(1))[-1].strip('"')
        tables.add(last)
    return (refs | tables) & names - {own}


def run_order(models: dict[str, str]) -> list[str]:
    names = set(models)
    deps = {n: dependencies(sql, names, n) for n, sql in models.items()}
    order, done = [], set()
    while len(order) < len(models):
        ready = sorted(n for n in models if n not in done and deps[n] <= done)
        if not ready:
            stuck = sorted(n for n in models if n not in done)
            raise SqlError("the models depend on each other in a cycle: " + ", ".join(stuck))
        order += ready
        done |= set(ready)
    return order


# ---------------------------------------------------------------- engines

def have_duckdb() -> bool:
    try:
        import duckdb  # noqa: F401
    except ImportError:
        return False
    return True


def choose_engine(engine: str) -> str:
    if engine == "warehouse":
        return engine  # the SQL runs in the warehouse named by FIXWITNESS_WAREHOUSE (see warehouse.py)
    if engine in ("auto", None, ""):
        return "duckdb" if have_duckdb() else "sqlite"
    if engine == "duckdb" and not have_duckdb():
        raise SqlError("engine 'duckdb' was requested but DuckDB is not installed (pip install duckdb)")
    if engine not in ("duckdb", "sqlite"):
        raise SqlError(f"unknown engine {engine!r}; use auto, duckdb or sqlite")
    return engine


def _quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


_ISO_DATETIME = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d{1,6})?)?")


def table_types(sample: bytes) -> dict[str, str]:
    """Column kinds of one sample table: integer, number, date or text.

    (Boolean comes only from types a warehouse or dbt gave the table, see kind_of; timestamp is also
    read from values that all look like 2024-09-01T15:01:00.)"""
    from fixwitness.cases import parse_sample, _type
    header, data = parse_sample(sample)
    kinds = {}
    for i, col in enumerate(header):
        values = [r[i] for r in data]
        kind = _type(values)
        if kind == "numeric":
            present = [v for v in values if v.strip()]
            kind = "integer" if present and all(_INTEGER.fullmatch(v) for v in present) else "number"
        kinds[col] = kind if kind in ("integer", "number", "date") else "text"
        if kinds[col] == "text":  # ISO timestamps (2024-09-01T15:01:00): date_trunc and date maths need a TIMESTAMP
            present = [v for v in values if v.strip()]
            if present and all(_ISO_DATETIME.fullmatch(v.strip()) for v in present):
                kinds[col] = "timestamp"
    return kinds


def kind_of(sql_type: str) -> str:
    """The kind of a column from the SQL type a database gave it (DuckDB, Postgres, Snowflake and
    BigQuery names)."""
    t = sql_type.upper().strip()
    if re.match(r"(U?(BIG|SMALL|TINY|HUGE)?INT(EGER)?\d*|U?HUGEINT|LONG|SHORT|SERIAL|BIGSERIAL)$", t):
        return "integer"
    if re.match(r"(NUMBER|NUMERIC|DECIMAL)\s*\(\s*\d+\s*,\s*0\s*\)$", t):  # Snowflake's integers: NUMBER(38,0)
        return "integer"
    if re.match(r"(DOUBLE|FLOAT\d*|REAL|DECIMAL|NUMERIC|BIGNUMERIC|NUMBER)", t):
        return "number"
    if t in ("BOOLEAN", "BOOL", "LOGICAL"):
        return "boolean"
    if t == "DATE":
        return "date"
    if t.startswith(("TIMESTAMP", "DATETIME")):
        return "timestamp"
    return "text"


def _column_type(kind: str, engine: str) -> str:
    if kind == "boolean":
        return "BOOLEAN" if engine == "duckdb" else "INTEGER"  # SQLite: true and false are 1 and 0
    if kind == "timestamp":
        return "TIMESTAMP" if engine == "duckdb" else "TEXT"
    if kind == "int32":
        return "INTEGER"
    if kind == "integer":
        return "BIGINT" if engine == "duckdb" else "INTEGER"
    if kind == "number":
        return "DOUBLE" if engine == "duckdb" else "REAL"
    if kind == "date":
        return "DATE" if engine == "duckdb" else "TEXT"
    return "VARCHAR" if engine == "duckdb" else "TEXT"


def _convert(value: str, sql_type: str, table: str, column: str):
    if value == "":
        return None
    if sql_type in ("BIGINT", "INTEGER"):
        if not _INTEGER.fullmatch(value):
            raise SqlError(f"value {value!r} in {table}.{column} is not an integer")
        number = int(value)
        if not -(2 ** 63) <= number < 2 ** 63:
            raise SqlError(f"value {value!r} in {table}.{column} does not fit a 64-bit integer")
        return number
    if sql_type in ("DOUBLE", "REAL"):
        if not _NUMBER.fullmatch(value):
            raise SqlError(f"value {value!r} in {table}.{column} is not a number")
        return float(value)
    if sql_type == "DATE":
        if not _DATE.fullmatch(value):
            raise SqlError(f"value {value!r} in {table}.{column} is not a date (YYYY-MM-DD)")
        try:
            return _dt.date.fromisoformat(value)
        except ValueError as exc:
            raise SqlError(f"value {value!r} in {table}.{column} is not a valid date") from exc
    if sql_type == "BOOLEAN":
        b = _BOOLEANS.get(value.strip().lower())
        if b is None:
            raise SqlError(f"value {value!r} in {table}.{column} is not true or false")
        return b
    if sql_type == "TIMESTAMP":
        return parse_timestamp(value, table, column)
    return value


def parse_timestamp(value: str, table: str = "?", column: str = "?") -> _dt.datetime:
    """A timestamp written the ways warehouses and dbt seeds write them. A zone is converted to UTC
    and dropped (the column holds times without a zone)."""
    m = _TIMESTAMP.fullmatch(value.strip())  # warehouses trim spaces when they read a timestamp
    if m is None:
        raise SqlError(f"value {value!r} in {table}.{column} is not a timestamp (YYYY-MM-DD HH:MM:SS)")
    y, mo, d, h, mi, sec, frac, zone = m.groups()
    try:
        out = _dt.datetime(int(y), int(mo), int(d), int(h or 0), int(mi or 0), int(sec or 0),
                           int((frac or "0")[:6].ljust(6, "0")))
    except ValueError as exc:
        raise SqlError(f"value {value!r} in {table}.{column} is not a valid timestamp") from exc
    if zone and zone.upper() not in ("Z", "UTC"):
        sign = -1 if zone[0] == "-" else 1
        digits = zone[1:].replace(":", "")
        offset = _dt.timedelta(hours=int(digits[:2]), minutes=int(digits[2:4] or 0))
        try:
            out = out - sign * offset
        except OverflowError as exc:
            raise SqlError(f"value {value!r} in {table}.{column} is out of the timestamp range") from exc
    return out


def typed_rows(name: str, text: str, types: dict[str, dict[str, str]],
               engine: str = "duckdb") -> tuple[list[str], list[str], list[list]]:
    """One table's header, column kinds and rows of typed values (empty cells are None)."""
    rows = list(csv.reader(io.StringIO(text, newline="")))
    if not rows:
        raise SqlError(f"table {name} has no header row")
    header, data = rows[0], rows[1:]
    if any(c == "" for c in header) or len(set(header)) != len(header):
        raise SqlError(f"table {name} has an empty or repeated column name")
    width = len(header)
    data = [r + [""] * (width - len(r)) if len(r) < width else r for r in data]
    if any(len(r) > width for r in data):
        raise SqlError(f"table {name} has a row with more cells than columns")
    kinds = [types.get(name, {}).get(c, "text") for c in header]  # columns not in the sample: text
    # Booleans and timestamps are read the same way on every engine; SQLite keeps timestamps as text.
    sql_types = [{"boolean": "BOOLEAN", "timestamp": "TIMESTAMP"}.get(k) or _column_type(k, engine) for k in kinds]
    values = [[_convert(v, t, name, c) for v, t, c in zip(r, sql_types, header)] for r in data]
    if engine == "sqlite":
        values = [[x.isoformat(" ") if isinstance(x, _dt.datetime) else x for x in r] for r in values]
    return header, kinds, values


_INT_BITS = {"SMALLINT": 16, "INT2": 16, "INTEGER": 32, "INT": 32, "INT4": 32, "TINYINT": 8, "INT1": 8}


def fits_exact(value: str, sql_type: str | None) -> bool:
    """Whether a value can be stored in a column of this exact SQL type (when the type is narrower
    than its kind: a 32-bit INTEGER, a TIMESTAMP, a BOOLEAN)."""
    if not sql_type or value == "":
        return True
    t = sql_type.upper().strip()
    bits = _INT_BITS.get(t)
    if bits is not None:
        try:
            return -(2 ** (bits - 1)) <= int(value.strip()) < 2 ** (bits - 1)
        except ValueError:
            return False
    kind = kind_of(t)
    try:
        if kind == "timestamp":
            parse_timestamp(value)
        elif kind == "boolean":
            _convert(value, "BOOLEAN", "?", "?")
        elif kind == "date":
            _convert(value.strip(), "DATE", "?", "?")
        elif kind == "integer":
            _convert(value, "BIGINT", "?", "?")
        elif kind == "number":
            _convert(value, "DOUBLE", "?", "?")
    except SqlError:
        return False
    return True


def seed_column_key(name: str) -> str:
    """How a seed's CSV header name and the column name dbt stored are matched: case and one layer
    of surrounding double quotes ignored."""
    n = name.strip()
    if len(n) >= 2 and n[0] == n[-1] == '"':
        n = n[1:-1].replace('""', '"')
    return n.lower()


def _skip_absent_pandas() -> None:
    """DuckDB tries `import pandas` for every value it binds. When pandas is not installed each try searches the
    whole path again (450,000 times in one model check), so remember that it is absent."""
    if "pandas" not in sys.modules and importlib.util.find_spec("pandas") is None:
        sys.modules["pandas"] = None


def load_tables(con, engine: str, tables: dict[str, str], types: dict[str, dict[str, str]],
                exact: dict[str, dict[str, str]] | None = None) -> None:
    """Create and fill each table. `exact`: the SQL type dbt gave a column (DuckDB only), used in
    place of the kind's default type so the models see the column exactly as dbt built it."""
    if engine == "duckdb":
        _skip_absent_pandas()
    for name, text in tables.items():
        header, kinds, values = typed_rows(name, text, types, engine)
        given = {seed_column_key(c): (c, t) for c, t in ((exact or {}).get(name) or {}).items()} \
            if engine == "duckdb" else {}
        # A seed's columns get the names dbt gave them (a header written "default" in quotes is
        # the column default when dbt does not quote seed columns).
        cols = ", ".join(f"{_quote(given[seed_column_key(c)][0])} {given[seed_column_key(c)][1]}"
                         if seed_column_key(c) in given else f"{_quote(c)} {_column_type(k, engine)}"
                         for c, k in zip(header, kinds))
        given = {k: v[1] for k, v in given.items()}
        con.execute(f"CREATE TABLE {_quote(name)} ({cols})")
        exact_text = [i for i, c in enumerate(header)
                      if re.match(r"(DECIMAL|NUMERIC|HUGEINT|UHUGEINT)", given.get(seed_column_key(c), ""), re.I)]
        if exact_text and values:  # exact numbers go in as written: no float on the way
            raw = list(csv.reader(io.StringIO(text, newline="")))[1:]
            for r, v in zip(raw, values):
                for i in exact_text:
                    if v[i] is not None:
                        v[i] = r[i].strip()
        if values:
            marks = ", ".join(["?"] * len(header))
            if engine == "duckdb":   # one statement per table: DuckDB's executemany costs one per row
                for start in range(0, len(values), 500):
                    chunk = values[start:start + 500]
                    con.execute(f"INSERT INTO {_quote(name)} VALUES " + ", ".join([f"({marks})"] * len(chunk)),
                                [v for row in chunk for v in row])
            else:
                con.executemany(f"INSERT INTO {_quote(name)} VALUES ({marks})", values)


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        if v != v:
            return "NaN"
        return repr(v)
    if isinstance(v, decimal.Decimal):
        return format(v.normalize(), "f") if v == v.to_integral_value() else format(v, "f")
    if isinstance(v, (_dt.date, _dt.datetime, _dt.time)):
        return v.isoformat()
    if isinstance(v, (bytes, bytearray)):
        return bytes(v).hex()
    return str(v)


def _connect(engine: str):
    if engine == "duckdb":
        import duckdb
        # DuckDB tries `import pandas` for every value it binds; without pandas each try searches the whole path again
        if "pandas" not in sys.modules and importlib.util.find_spec("pandas") is None:
            sys.modules["pandas"] = None   # the import now fails at once
        # Several cases run at once, each in its own DuckDB: each gets a share of memory, so one
        # runaway query (a date spine from 1970) fails its own case instead of the machine.
        limit = os.environ.get("FIXWITNESS_DUCKDB_MEMORY", "2GB")
        # The tables arrive as values, never as file paths, so the query has no reason to touch the host:
        # with external access off, read_csv/read_parquet/COPY/ATTACH fail, and DuckDB refuses to turn it back on.
        con = duckdb.connect(":memory:", config={"memory_limit": limit, "threads": 2,
                                                 "enable_external_access": False})
        # Postgres `j #>> '{a,b}'` / `j #> '{a,b}'` reach DuckDB as JSONB_EXTRACT_SCALAR / JSONB_EXTRACT (sqlglot
        # leaves them untranslated). A text-array path is a JSON pointer: '{a,0,b}' -> '/a/0/b'.
        con.execute("create or replace macro jsonb_extract_scalar(j, p) as "
                    "json_extract_string(cast(j as json), '/' || replace(trim(cast(p as varchar), '{}'), ',', '/'))")
        con.execute("create or replace macro jsonb_extract(j, p) as "
                    "json_extract(cast(j as json), '/' || replace(trim(cast(p as varchar), '{}'), ',', '/'))")
        return con
    import sqlite3
    return sqlite3.connect(":memory:")


def _result_csv(cur, ordered: bool) -> bytes:
    header = [d[0] for d in (cur.description or [])]
    rows = [[_cell(v) for v in r] for r in cur.fetchall()]
    if not ordered:
        rows.sort()
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue().encode("utf-8")


def run_query(sql: str, bundle: bytes, engine: str = "auto", dbt: str = "auto", ordered: bool = False,
              dialect: str | None = None) -> bytes:
    """Load the bundle's tables, run the query and return the result as CSV bytes."""
    tables, types = read_bundle(bundle)
    engine = choose_engine(engine)
    sql = prepare(sql, dbt, dialect, engine, set(tables))
    if engine == "warehouse":
        from fixwitness.warehouse import Session, url_from_env
        with Session(url_from_env()) as wh:
            wh.load(tables, types)
            return _result_csv(wh.query(sql), ordered)
    con = _connect(engine)
    try:
        load_tables(con, engine, tables, types)
        return _result_csv(con.execute(sql), ordered)
    finally:
        con.close()


def run_pipeline(root: Path, bundle: bytes, engine: str = "auto", dbt: str = "auto", ordered: bool = False,
                 dialect: str | None = None, outputs: list[str] | None = None) -> bytes:
    """Run every model in a folder in dependency order; return each model's result."""
    tables, types = read_bundle(bundle)
    engine = choose_engine(engine)
    models = {name: p.read_text(encoding="utf-8") for name, p in find_models(root).items()}
    clash = sorted(set(models) & set(tables))
    if clash:
        raise SqlError(f"model(s) {', '.join(clash)} have the same name as an input table")
    wanted = outputs or sorted(models)
    order_file = root / "fixwitness_order.txt"  # written for dbt projects, from dbt's own graph
    types_file = root / TYPES_FILE
    exact, exact_adapter = None, None
    if types_file.is_file():  # the types dbt gave the seeds, in the database it compiled with
        data = json.loads(types_file.read_text(encoding="utf-8"))
        exact, exact_adapter = (data["types"], data["adapter"]) if "adapter" in data else (data, "duckdb")
    deps_file = root / "fixwitness_deps.json"
    needed = None
    if deps_file.is_file():  # dbt: only the models the compared outputs read are built
        deps = json.loads(deps_file.read_text(encoding="utf-8"))
        needed, todo = set(), [w for w in wanted if w in models]
        while todo:
            m = todo.pop()
            if m not in needed:
                needed.add(m)
                todo += [d for d in deps.get(m, ()) if d in models]
    if engine == "warehouse":
        from fixwitness.warehouse import Session, ident, url_from_env
        results = {}
        quoted = order_file.is_file()  # dbt: the compiled SQL quotes every relation name it reads
        with Session(url_from_env()) as wh:
            wh.load(tables, types, exact if exact_adapter == wh.kind else None, quoted)
            names = order_file.read_text(encoding="utf-8").split() if order_file.is_file() else run_order(models)
            for name in names:
                if needed is not None and name not in needed:
                    continue
                wh.create_as(name, prepare(models[name], dbt, dialect, engine, set(tables) | set(models)), quoted)
            for name in wanted:
                if name in models:
                    results[name] = _result_csv(wh.query(f"SELECT * FROM {ident(name, wh.kind, quoted)}"), ordered)
        return make_outputs(results)
    con = _connect(engine)
    results: dict[str, bytes] = {}
    try:
        load_tables(con, engine, tables, types, exact if exact_adapter == engine else None)
        names = order_file.read_text(encoding="utf-8").split() if order_file.is_file() else run_order(models)
        for name in names:
            if needed is not None and name not in needed:
                continue
            sql = prepare(models[name], dbt, dialect, engine, set(tables) | set(models))
            con.execute(f"CREATE TABLE {_quote(name)} AS {sql}")
        for name in wanted:
            if name in models:
                results[name] = _result_csv(con.execute(f"SELECT * FROM {_quote(name)}"), ordered)
    finally:
        con.close()
    return make_outputs(results)  # a wanted model this side does not have is left out, and reported


# ---------------------------------------------------------------- cases

def _repeats_a_key(content: bytes, column: str | None, value: str | None) -> bool:
    """True when the case's value also appears in another row of the same column."""
    if not column or value is None:
        return False
    rows = list(csv.reader(io.StringIO(content.decode("utf-8-sig"), newline="")))
    if not rows or column not in rows[0]:
        return False
    i = rows[0].index(column)
    cells = [r[i] for r in rows[1:] if i < len(r)]
    return cells.count(value) > 1

# Categories that test how a program parses CSV text. In SQL mode fixwitness loads the tables
# itself, so these would only repeat other cases.
SQL_SKIP_CATEGORIES = {"header-names"}
SQL_SKIP_VALUES = ("<CRLF line endings>",)


_KEY = re.compile(r"(?:^|_)id$", re.I)


def _names_for(table: str, strong: bool = False) -> set[str]:
    """What a key column may call a table's rows: orders -> order; shopify_order_data -> order.

    `strong`: only the forms that are the table's whole name (with or without a package prefix), not
    the last word alone: `marketo_lead_data` is the table of `lead_id`; `marketo_activity_merge_leads_data`
    only ends in the same word."""
    t = re.sub(r"(_(data|history|tmp|raw|table))+$", "", table.lower())  # conversation_history_data -> conversation
    words = t.split("_")
    forms = {t} if strong else {t, words[-1]}
    if len(words) > 1:
        forms.add("_".join(words[1:]))  # without a prefix such as the package name
    for f in list(forms):
        if f.endswith("ies"):
            forms.add(f[:-3] + "y")
        elif f.endswith("es") and f[:-2].endswith(("s", "x", "ch", "sh")):
            forms.add(f[:-2])
        elif f.endswith("s") and not f.endswith("ss"):
            forms.add(f[:-1])
    return forms


def contract_breaks(tables: dict[str, str | bytes], contracts: list[dict]) -> set[int]:
    """Which of the project's own tests (see dbtmode.Graph.contracts) these tables break: the
    indexes of the contracts broken. NULLs are allowed by unique and accepted_values, as in dbt."""
    broken = set()
    parsed: dict[str, tuple[list[str], list[list[str]]]] = {}
    for i, c in enumerate(contracts):
        t = c["table"]
        if t not in tables:
            continue
        if t not in parsed:
            text = tables[t].decode("utf-8-sig") if isinstance(tables[t], bytes) else tables[t]
            rows = list(csv.reader(io.StringIO(text, newline="")))
            parsed[t] = (rows[0], rows[1:]) if rows else ([], [])
        header, data = parsed[t]
        lower = {h.lower(): j for j, h in enumerate(header)}
        idx = [lower.get(col.lower()) for col in c["columns"]]
        if None in idx:
            continue
        cells = [tuple(r[j] if j < len(r) else "" for j in idx) for r in data]
        if c["test"] == "not_null":
            bad = any(v[0] == "" for v in cells)
        elif c["test"] == "unique":
            keys = [v for v in cells if len(idx) > 1 or v[0] != ""]
            bad = len(keys) != len(set(keys))
        elif c["test"] == "accepted_values":
            allowed = set(c.get("values") or [])
            bad = any(v[0] != "" and v[0] not in allowed for v in cells)
        else:
            bad = False
        if bad:
            broken.add(i)
    return broken


def link_tables(tables: dict[str, bytes], types: dict[str, dict[str, str]],
                rows: int = 3, unique: set[tuple[str, str]] | None = None,
                exact: dict[str, dict[str, str]] | None = None) -> tuple[dict[str, bytes], list[str]]:
    """Make the samples' keys join when they don't.

    Tables sampled one by one rarely share key values (200 orders and 200 customers taken
    separately seldom match), so joins match nothing and a change to join logic can't show. A
    column named after another table (`customer_id`, with a table `customers` keyed by `id` or
    `customer_id`) whose values match none of that table's keys gets that table's keys instead:
    rows take the keys of the other table's first `rows` rows, so the rows of every case still join,
    and several rows point at one key: two rows per key for the first linked column (one to many),
    alternating for a second (so a link table's pairs stay distinct and both sides fan out). A
    column declared unique gets one key per row. Columns whose values already match some key, or
    that could name several tables, are left as they are. Returns the tables and the links made.
    """
    from fixwitness.cases import parse_sample
    parsed = {}
    for t, data in tables.items():
        try:
            parsed[t] = parse_sample(data)
        except Exception:
            continue
    out, links = dict(tables), []
    from fixwitness import cases as _cases_mod
    changed_words = {w.lower() for w in _WORD.findall(_cases_mod.LAST_CHANGE[0] + "\n" + _cases_mod.LAST_CHANGE[1])}
    strong_links = 0
    for b, (hb, rb) in parsed.items():
        changed = [list(r) for r in rb]
        nth = 0  # how many of this table's columns were linked so far
        for j, col in enumerate(hb):
            if not _KEY.search(col) or col.lower() == "id":
                continue
            ref = col[:-3].lower()
            found = []
            for a, (ha, ra) in parsed.items():
                if a == b or ref not in _names_for(a):
                    continue
                key = col if col in ha else ("id" if "id" in ha else None)
                if key is not None:
                    found.append((a, key))
            if len(found) > 1 and col.lower() in changed_words and strong_links < MAX_STRONG_LINKS:
                # several tables end in this word (marketo_lead_data and marketo_activity_merge_leads_data
                # for lead_id): the one whose whole name it is, if exactly one. Only for a column the change
                # names, and for a few tables only: linking every table that has `lead_id` took marketo past
                # 1500 s (554 to 606 s without it).
                whole = [f for f in found if ref in _names_for(f[0], strong=True)]
                if len(whole) == 1:
                    found, strong_links = whole, strong_links + 1
            if len(found) != 1:
                continue
            a, key = found[0]
            ha, ra = parsed[a]
            if types.get(a, {}).get(key) != types.get(b, {}).get(col):
                continue
            ex_a = {seed_column_key(c): t for c, t in ((exact or {}).get(a) or {}).items()}.get(seed_column_key(key))
            ex_b = {seed_column_key(c): t for c, t in ((exact or {}).get(b) or {}).items()}.get(seed_column_key(col))
            if ex_a and ex_b and ex_a.lower() != ex_b.lower():
                continue  # e.g. BIGINT keys would not fit an INTEGER column
            keys = list(dict.fromkeys(r[ha.index(key)] for r in ra if r[ha.index(key)] != ""))
            mine = {r[j] for r in rb if r[j] != ""}
            if not keys or not mine or mine & set(keys):
                continue
            first = keys[: max(1, min(rows, len(keys)))]
            declared_unique = (b, col.lower()) in (unique or set())
            if declared_unique:  # declared unique: one row per key, never repeated
                if len([r for r in changed if r[j] != ""]) > len(keys):
                    continue
                first = keys
            for i, r in enumerate(changed):
                if r[j] == "":
                    continue
                if declared_unique:
                    r[j] = first[i]
                elif nth == 0:  # one-to-many: two rows per key (0, 0, 1, 1, ...)
                    r[j] = first[(i // 2) % len(first)]
                elif nth == 1:  # a second key alternates, so each pair of keys is new: (0,0) (0,1) (1,0)
                    r[j] = first[i % min(2, len(first))]
                else:
                    r[j] = first[i % len(first)]
            nth += 1
            links.append(f"{b}.{col} -> {a}.{key}")
        if changed != [list(r) for r in rb]:
            buf = io.StringIO()
            w = csv.writer(buf, lineterminator="\n")
            w.writerow(hb)
            w.writerows(changed)
            out[b] = buf.getvalue().encode("utf-8")
    return out, links


# ---------------------------------------------------------------- values the change itself points at

INT_LIMIT = 2147483648  # one above the largest 32-bit INTEGER
_INT_CAST = re.compile(
    r"cast\(\s*(?:\w+\.)?(\w+)\s+as\s+(?:\{\{\s*dbt\.type_int\(\)\s*\}\}|(?:int|integer|int4|signed)\b)"
    r"|(?:\w+\.)?(\w+)\s*::\s*(?:int|integer|int4)\b", re.I)
_JSON_CALL = re.compile(r"(?:json_parse|json_extract\w*|json_value|json_query|parse_json|get_json_object)\s*\(", re.I)
_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
MAX_EDGE_CASES = 12
MAX_STRONG_LINKS = 8  # tables linked by the whole-name preference in one run


def _json_objects(text: str, leaf: str) -> list[str]:
    """Minimal JSON objects shaped like the paths a change reads with a JSON function: for
    `json_parse(col, ['relationships', 'attributed-event', 'data', 'id'])` or `json_extract(col, '$.a.b')`
    the object {"relationships": {"attributed-event": {"data": {"id": <leaf>}}}}."""
    found: list[list[str]] = []
    for m in _JSON_CALL.finditer(text):
        call = text[m.end(): m.end() + 300]
        keys: list[str] = []
        listed = re.search(r"\[([^\]]*)\]", call)
        if listed:
            keys = re.findall(r"['\"]([^'\"]+)['\"]", listed.group(1))
        else:
            path = re.search(r"['\"]\$([^'\"]*)['\"]", call)
            if path:
                keys = [k for k in re.split(r"[.\[\]]+", path.group(1).replace("'", "").replace('"', "")) if k]
        if keys and keys not in found:
            found.append(keys)
    out = []
    for keys in found[:4]:
        obj: object = leaf
        for k in reversed(keys):
            obj = {k: obj}
        out.append(json.dumps(obj, separators=(",", ":")))
    return out


def edge_value_cases(tables: dict[str, bytes], types: dict[str, dict[str, str]], removed: str, added: str,
                     rows: int = 3) -> list[tuple[str, str, str, str, list[str], list[list[str]], dict]]:
    """Cases built from what the changed lines do (`removed`, `added`: the text of the lines the change
    took out and put in). Each is (category, table, label, value, header, body, types):

    * int-overflow: a column the change casts to an integer gets 2147483648, which does not fit a
      32-bit INTEGER (a cast to int that became bigint, or the other way round, differs only there);
    * json-shape: a JSON function reads a path from a text column that holds JSON objects: that column
      gets a minimal object that has the path (a new shape of the same document);
    * new-column: the change reads a column the table lacks, named like an existing one
      (`start_date_time` beside `start_date`): the table gets it, filled from its sibling, and the
      sibling is NULL in that row (the connector now fills the new column and leaves the old one empty).
    """
    from fixwitness.cases import parse_sample
    text = removed + "\n" + added
    parsed = {}
    for t, data in tables.items():
        try:
            parsed[t] = parse_sample(data)
        except Exception:
            continue
    out: list = []
    casts = {(m.group(1) or m.group(2)).lower() for m in _INT_CAST.finditer(text)}
    json_columns_wanted = bool(_JSON_CALL.search(text))
    words = {w.lower() for w in _WORD.findall(added)}
    present = {c.lower() for h, _ in parsed.values() for c in h}
    for t, (header, data) in parsed.items():
        if not data:
            continue
        base = [list(r) for r in data[:rows]]
        target = min(1, len(base) - 1)
        kinds = types.get(t, {})
        for i, col in enumerate(header):
            kind = kinds.get(col)
            if col.lower() in casts and kind in ("text", "numeric"):
                body = [list(r) for r in base]
                body[target][i] = str(INT_LIMIT)
                out.append(("int-overflow", t, col, str(INT_LIMIT), header, body, types))
            if json_columns_wanted and kind == "text" and any(r[i].lstrip().startswith("{") for r in data):
                leaf = base[0][0] if base and base[0] and base[0][0] else "x"
                for obj in _json_objects(text, leaf):
                    body = [list(r) for r in base]
                    body[target][i] = obj
                    out.append(("json-shape", t, col, obj, header, body, types))
        for ident in dict.fromkeys(w for w in _WORD.findall(added) if w.lower() not in present):
            for i, col in enumerate(header):
                if ident.lower().startswith(col.lower() + "_") and kinds.get(col) in ("date", "timestamp", "text"):
                    body = [r + [r[i]] for r in base]
                    v = base[target][i]
                    if v.strip():
                        body[target][-1] = v + " 00:00:00" if _DATE_ONLY.fullmatch(v.strip()) else v
                        body[target][i] = ""
                    new_types = {**types, t: {**kinds, ident: "timestamp" if kinds.get(col) != "text" else "text"}}
                    out.append(("new-column", t, ident, f"<adds column {ident}>", header + [ident], body, new_types))
                    break
    return out[:MAX_EDGE_CASES]


def target_row(base: list) -> int:
    """The row an edit goes to: the second row when there is one."""
    return min(1, len(base) - 1)


def orphan_value(value: str, kind: str | None) -> str:
    """A key value that no row of the parent table has."""
    v = value.strip()
    if kind in ("integer", "number") and re.fullmatch(r"-?\d+", v):
        return str(900_000_000 + abs(int(v)) % 1000)
    return f"orphan-{v}"[:60] if v else "orphan-key"


def generate_sql_cases(tables: dict[str, bytes], types: dict[str, dict[str, str]],
                       columns: list[str] | None = None, rows: int = 3, max_cases: int = 300,
                       seed: int = 1337, review: list[str] | None = None,
                       incident_tables: dict[str, bytes] | None = None, focus: list[str] | None = None,
                       exact: dict[str, dict[str, str]] | None = None):
    """Cases for a query over several tables: vary one table at a time, keep the others as sampled.

    `columns` may name columns as "table.column" (or just "column" when only one table has it).
    When there are more cases than max_cases, one case of every (column, category) pair is kept
    first, so each kind of input reaches each column; the rest is a seeded random sample.
    """
    import random
    from fixwitness.cases import Case, generate_cases, parse_sample, UNQUOTED, IN_NOTE_UNQUOTED

    wanted: dict[str, list[str]] = {}
    for spec in columns or []:
        if "." in spec and spec.split(".", 1)[0] in tables:
            t, c = spec.split(".", 1)
            wanted.setdefault(t, []).append(c)
            continue
        owners = [t for t, data in tables.items() if spec in types.get(t, {})]
        if not owners:
            raise ValueError(f"column {spec!r} is not in any table ({', '.join(tables)})")
        if len(owners) > 1:
            raise ValueError(f"column {spec!r} is in several tables ({', '.join(owners)}); write it as table.column")
        wanted.setdefault(owners[0], []).append(spec)
    exact_keys = {t: {seed_column_key(c): ty for c, ty in cols.items()} for t, cols in (exact or {}).items()}

    def loadable(t: str, data: bytes) -> bool:
        """Could a warehouse load this table with the sample's column types (and the exact types dbt
        gave them, such as a 32-bit INTEGER)? (No: skip the case.)"""
        try:
            rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig"), newline="")))
            header = rows[0]
            known = exact_keys.get(t, {})
            for r in rows[1:]:
                for col, v in zip(header, r):
                    _convert(v, _column_type(types.get(t, {}).get(col, "text"), "duckdb"), t, col)
                    if known and not fits_exact(v, known.get(seed_column_key(col))):
                        return False
        except (SqlError, UnicodeDecodeError, csv.Error, IndexError):
            return False
        return True

    names = [t for t in tables if not columns or t in wanted]
    fk_edges: dict[str, list] = {}
    if len(tables) > 1:
        from fixwitness.fksample import find_edges
        parsed = {}
        for t, data in tables.items():
            h, d = parse_sample(data)
            parsed[t] = (h, d)
        for e in find_edges(parsed):
            fk_edges.setdefault(e.child, []).append(e)
    cases = []
    own_values = set()  # cases made from the sample's own value (PAID for paid): kept first under the cap
    for t in names:
        sub = generate_cases(tables[t], wanted.get(t), rows, 5000, seed, review, None, False,
                             (incident_tables or {}).get(t))
        for c in sub:
            if c.category in SQL_SKIP_CATEGORIES or c.value in SQL_SKIP_VALUES:
                continue
            if c.value and (c.value.endswith(UNQUOTED) or c.value.endswith(IN_NOTE_UNQUOTED)):
                continue  # the same table once loaded
            if not loadable(t, c.content):
                continue  # e.g. "1,250" in a numeric column: the table could not hold it
            kind = c.kind
            if kind == "valid" and "duplicate" in (review or []) and _repeats_a_key(c.content, c.column, c.value):
                kind = "review"  # the value equals another row's: a duplicate key, which is under review
            cases.append(Case(id=f"{len(cases):03d}", category=c.category, kind=kind,
                              column=f"{t}.{c.column}" if c.column else t,
                              value=c.value, content=lazy_bundle(tables, t, c.content, types)))
        # SQL-specific: a column that is entirely NULL (aggregates and COALESCE differ), and a whole
        # row repeated (DISTINCT, UNION and join fan-out differ).
        header, data = parse_sample(tables[t])
        base = data[:rows]
        extra = []
        for col in wanted.get(t) or header:
            i = header.index(col)
            extra.append(("null-column", f"{t}.{col}", "<all NULL>", [r[:i] + [""] + r[i + 1:] for r in base]))
        extra.append(("duplicate-row", t, "<first row repeated>", [base[0]] + base))
        # A row whose key points at nothing (a payment for an order that is not in the orders table): an
        # INNER JOIN drops it where a LEFT JOIN keeps it. The keys are found by value, as in fksample.
        for edge in fk_edges.get(t, []):
            i = edge.child_col
            if wanted.get(t) and header[i] not in wanted[t]:
                continue
            body = [list(r) for r in base]
            old_v = body[target_row(base)][i]
            body[target_row(base)][i] = orphan_value(old_v, types.get(t, {}).get(header[i]))
            extra.append(("orphan-key", f"{t}.{header[i]}", f"{body[target_row(base)][i]} (no row in {edge.parent})", body))
        # The row's own text in another case or with padding: SQL comparisons are exact, so a
        # LOWER(), UPPER() or TRIM() added to a filter or join changes which rows match.
        target = min(1, len(base) - 1)
        for col in wanted.get(t) or header:
            if types.get(t, {}).get(col) != "text":
                continue
            i = header.index(col)
            v = base[target][i]
            variants = [("case", x) for x in dict.fromkeys((v.upper(), v.lower(), v.title()))] + \
                       [("whitespace", " " + v), ("whitespace", v + " ")]
            for category, x in variants:
                if x == v or not v.strip():
                    continue
                body = [list(r) for r in base]
                body[target][i] = x
                extra.append((category, f"{t}.{col}", x, body))
        # Booleans and timestamps (types dbt or a warehouse gave the table): the other truth value,
        # and the times where day, month and year logic and clock changes go wrong.
        for col in wanted.get(t) or header:
            kind = types.get(t, {}).get(col)
            i = header.index(col)
            v = base[target][i].strip()
            if kind == "boolean":
                b = _BOOLEANS.get(v.lower())
                for x in (["false" if b else "true"] if b is not None else ["true", "false"]):
                    body = [list(r) for r in base]
                    body[target][i] = x
                    extra.append(("flip", f"{t}.{col}", x, body))
            elif kind == "timestamp":
                try:
                    when = parse_timestamp(v) if v else _dt.datetime(2026, 1, 15, 9, 30)
                except SqlError:
                    continue
                day = when.date()
                nxt = [f"{day + _dt.timedelta(days=1)} 00:00:00"] if day < _dt.date.max else []
                for x in [f"{day} 00:00:00", f"{day} 23:59:59.999999", *nxt,
                          f"{day.year}-12-31 23:59:59", "2024-02-29 12:00:00", "1970-01-01 00:00:00",
                          "2026-03-08 02:30:00", "2026-11-01 01:30:00"]:
                    if x == v:
                        continue
                    body = [list(r) for r in base]
                    body[target][i] = x
                    extra.append(("time-edge", f"{t}.{col}", x, body))
        for category, column, value, body in extra:
            buf = io.StringIO()
            w = csv.writer(buf, lineterminator="\n")
            w.writerow(header)
            w.writerows(body)
            content = buf.getvalue().encode("utf-8")
            if not loadable(t, content):
                continue
            kind = "review" if category in (review or []) else "valid"
            if category in ("case", "whitespace"):
                own_values.add(len(cases))
            cases.append(Case(id=f"{len(cases):03d}", category=category, kind=kind, column=column, value=value,
                              content=lazy_bundle(tables, t, content, types)))
    from fixwitness import cases as _cases_mod
    for category, t, col, value, header, body, new_types in edge_value_cases(tables, types, *_cases_mod.LAST_CHANGE, rows):
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(header)
        w.writerows(body)
        content = buf.getvalue().encode("utf-8")
        if not loadable(t, content):
            continue
        cases.append(Case(id=f"{len(cases):03d}", category=category, kind="valid", column=f"{t}.{col}", value=value,
                          content=lazy_bundle(tables, t, content, new_types)))
    if len(cases) > max_cases:
        # Under the cap, in this order: one case of every kind for the columns the change touched,
        # then (up to a third of the budget) their other cases, then one case of every kind for every
        # other column, then the touched columns' remaining cases, then a seeded random sample.
        focused = set(focus or [])
        seen = set()
        first_f, more_f, first, rest = [], [], [], []
        for i in sorted(range(len(cases)), key=lambda i: (i not in own_values, i)):
            c = cases[i]
            key = (c.column, c.category)
            if c.column in focused:
                (first_f if key not in seen else more_f).append(i)
            else:
                (first if key not in seen else rest).append(i)
            seen.add(key)
        # Within each group the categories take turns, so no kind of input is starved by the tables
        # that happen to come first (a divide-by-zero on `quantity` needs the numeric case, not a
        # tenth case of upper/lower on a table that came earlier).
        rank = {c: n for n, c in enumerate(focus or [])}  # the focus list is in order of relevance

        # Kinds that change which rows exist or which values are NULL, zero or flipped come before the
        # text variants (case, whitespace, quotes ...): they decide joins, counts and divisions.
        structural = {"null-column", "empty", "duplicate-row", "duplicate", "numeric-format", "flip",
                      "time-edge", "pairs", "int-overflow", "json-shape", "new-column", "orphan-key"}

        def interleave(indexes: list[int]) -> tuple[list[int], list[int]]:
            """(structural cases, text cases), each with the kinds taking turns."""
            by_cat: dict[str, list[int]] = {}
            for i in sorted(indexes, key=lambda i: rank.get(cases[i].column, len(rank))):  # stable
                by_cat.setdefault(cases[i].category, []).append(i)
            parts = []
            for group in (sorted(k for k in by_cat if k in structural),
                          sorted(k for k in by_cat if k not in structural)):
                lanes, out = [by_cat[k] for k in group], []
                for n in range(max((len(x) for x in lanes), default=0)):
                    out += [x[n] for x in lanes if n < len(x)]
                parts.append(out)
            return parts[0], parts[1]

        # A NULL or empty value in every column is cheap and decides joins and counts, so every column's
        # structural cases come before the focus columns' extra variants.
        fs, ft = interleave(first_f)
        os_, ot = interleave(first)
        order = fs + ft + os_ + more_f[: max_cases // 3] + ot + more_f[max_cases // 3:]
        chosen = set(order[:max_cases])
        budget = max_cases - len(chosen)
        rest.sort()
        chosen |= set(random.Random(seed).sample(rest, min(max(0, budget), len(rest))))
        cases = [c for i, c in enumerate(cases) if i in chosen]
    for i, c in enumerate(cases):
        c.id = f"{i:03d}"
    return cases
