"""Run the old and new SQL on a real Postgres server instead of DuckDB (off by default).

`fixwitness dbt-impact --postgres-url postgres://USER@HOST:PORT/DB` turns it on for Postgres projects. Without it
a Postgres project is declined ("a DuckDB result has not been measured against it"), because DuckDB and Postgres
differ on integer division, NULL ordering, numeric rounding and types. With it, every generated input is loaded
into TEMP tables on that server and both queries run there as written, with no translation; the tables are dropped
when each input's transaction is rolled back, so nothing is left behind and nothing else in the database is read.

Column types: the type a dbt source or seed declares (`numeric(10,2)`, `integer`, ...) is used as written, so a
value is stored the way the real table would store it. Columns with no declared type get a wide type per kind.
An input whose values do not fit a declared type (for example 1e12 in numeric(10,2)) cannot exist in the real
table: it is skipped for both queries alike and counted as an input on which both failed.

The password never goes in the URL (it would be recorded): use PGPASSWORD or ~/.pgpass, as in warehouse mode.
"""
from __future__ import annotations

import contextlib
import contextvars
import re

from fixwitness.equiv.adapter import Table

POSTGRES_DIALECTS = ("postgres", "postgresql")
KIND_TYPES = {"integer": "BIGINT", "number": "NUMERIC", "text": "TEXT", "boolean": "BOOLEAN", "date": "DATE",
              "timestamp": "TIMESTAMP"}
_SAFE_TYPE = re.compile(r"^[A-Za-z][A-Za-z0-9_ ]*(\(\s*\d+\s*(,\s*\d+\s*)?\))?( without time zone| with time zone)?$", re.I)

_ACTIVE: contextvars.ContextVar[dict | None] = contextvars.ContextVar("fixwitness_pgrun", default=None)


class LoadError(Exception):
    """The generated input cannot be stored in the declared column types (it cannot exist in the real table)."""


def is_postgres(dialect: str | None) -> bool:
    return (dialect or "").lower() in POSTGRES_DIALECTS


def active(dialect: str | None) -> bool:
    return _ACTIVE.get() is not None and is_postgres(dialect)


def _connect(url: str):
    from fixwitness.warehouse import parse_url
    info = parse_url(url)
    if info["kind"] != "postgres":
        raise ValueError(f"--postgres-url must be a postgres:// URL, not {info['kind']}://")
    import psycopg
    con = psycopg.connect(host=info["host"], port=info["port"] or 5432, user=info["user"],
                          dbname=info["path"] or None)
    with con.cursor() as cur:
        cur.execute("SET statement_timeout TO '20s'")
    con.commit()
    return con


@contextlib.contextmanager
def engine(url: str, declared: dict | None = None):
    """Within this block, Postgres SQL checked by sqlequiv runs on the server at `url`.
    `declared`: {table: {column: SQL type as the project declares it}} (lower-case names)."""
    con = _connect(url)
    token = _ACTIVE.set({"con": con, "declared": {t.lower(): {c.lower(): ty for c, ty in cols.items()}
                                                  for t, cols in (declared or {}).items()}})
    try:
        yield
    finally:
        _ACTIVE.reset(token)
        con.close()


def _qi(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def column_type(table: str, column: str, kind: str) -> str:
    st = _ACTIVE.get() or {}
    given = (st.get("declared") or {}).get(table.lower(), {}).get(column.lower())
    if given and _SAFE_TYPE.match(given.strip()):
        return given.strip()
    return KIND_TYPES.get(kind, "TEXT")


def execute(sql: str, schema: dict[str, dict[str, str]], tables: dict[str, list[tuple]]) -> Table:
    """Load `tables` into TEMP tables named as in `schema`, run `sql` as written, roll everything back."""
    st = _ACTIVE.get()
    if st is None:
        raise RuntimeError("pgrun.execute called outside pgrun.engine")
    con = st["con"]
    try:
        with con.cursor() as cur:
            try:
                for t, cols in schema.items():
                    defs = ", ".join(f"{_qi(c)} {column_type(t, c, k)}" for c, k in cols.items())
                    cur.execute(f"CREATE TEMP TABLE {_qi(t)} ({defs}) ON COMMIT DROP")
                    rows = tables.get(t, [])
                    if rows:
                        marks = ", ".join(["%s"] * len(cols))
                        cur.executemany(f"INSERT INTO {_qi(t)} VALUES ({marks})", rows)
            except Exception as exc:
                raise LoadError(f"input does not fit the declared column types: {type(exc).__name__}: {exc}"[:300]) from exc
            cur.execute(sql)
            cols = [d[0].lower() for d in (cur.description or [])]
            return Table(cols, [tuple(r) for r in cur.fetchall()])
    finally:
        con.rollback()
