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

_TEXTUAL = re.compile(r"^(text|varchar|char|character|bpchar)", re.I)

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
def local(state: dict):
    """Within this block, run on the throwaway server of fixwitness.pglocal (read-only queries, names as written)."""
    state["local"] = True
    token = _ACTIVE.set(state)
    try:
        yield
    finally:
        _ACTIVE.reset(token)


def is_local() -> bool:
    st = _ACTIVE.get()
    return bool(st and st.get("local"))


def _type_name(con, oid: int) -> str:
    info = con.adapters.types.get(oid)
    return info.name if info else str(oid)


def _execute_local(st: dict, sql: str, schema, tables) -> Table:
    import time
    if time.monotonic() > st["deadline"]:
        st["resource_error"] = "the time budget for this check ran out"
        raise RuntimeError(st["resource_error"])
    con = st["con"]
    try:
        with con.cursor() as cur:
            try:
                for t, cols in schema.items():
                    collate = f' COLLATE "{st["collation"]}"' if st.get("collation") else ""
                    defs = ", ".join(f"{_qi(c)} {ty}{collate if _TEXTUAL.match(ty) else ''}"
                                     for c, ty in ((c, column_type(t, c, k)) for c, k in cols.items()))
                    where = st["schemas"].get(t, "")
                    if where:
                        cur.execute(f"CREATE SCHEMA IF NOT EXISTS {_qi(where)}")
                        name = f"{_qi(where)}.{_qi(t)}"
                        cur.execute(f"CREATE TABLE {name} ({defs})")
                    else:
                        name = _qi(t)
                        cur.execute(f"CREATE TEMP TABLE {name} ({defs}) ON COMMIT DROP")
                    rows = tables.get(t, [])
                    if rows:
                        cur.executemany(f"INSERT INTO {name} VALUES ({', '.join(['%s'] * len(cols))})", rows)
            except Exception as exc:
                raise LoadError(f"input does not fit the column types: {type(exc).__name__}: {exc}"[:300]) from exc
            if st.get("timezone"):
                cur.execute("SELECT set_config('TimeZone', %s, true)", (st["timezone"],))
            if st.get("search_path"):
                cur.execute("SELECT set_config('search_path', %s, true)",
                            (", ".join(_qi(n) for n in st["search_path"]) + ", public",))
            cur.execute("SET TRANSACTION READ ONLY")
            try:
                cur.execute(sql, prepare=True)   # extended protocol: the server refuses a second statement
                out = [tuple(r) for r in cur.fetchall()]
            except Exception as exc:
                code = getattr(exc, "sqlstate", "") or ""
                if code == "57014" or code[:2] in ("53", "54", "58"):
                    st["resource_error"] = f"{type(exc).__name__} ({code})"
                raise
            if sql in st["counted"]:
                st["columns"][sql] = [(d[0], _type_name(con, d.type_code)) for d in cur.description]
            if out and sql in st["counted"]:   # probe queries of the coverage check do not count as exercising it
                st["rows_seen"].add(repr(sorted((t, sorted(map(repr, r))) for t, r in tables.items())))
            return Table([d[0] for d in cur.description], out)   # as Postgres names them: "A" is not a
    finally:
        con.rollback()


@contextlib.contextmanager
def engine(url: str, declared: dict | None = None):
    """Within this block, Postgres SQL checked by sqlequiv runs on the server at `url`.
    `declared`: {table: {column: SQL type as the project declares it}} (lower-case names)."""
    con = _connect(url)
    token = _ACTIVE.set({"con": con, "url": url, "declared": {t.lower(): {c.lower(): ty for c, ty in cols.items()}
                                                             for t, cols in (declared or {}).items()}})
    try:
        yield
    finally:
        _ACTIVE.reset(token)
        con.close()


@contextlib.contextmanager
def own_connection():
    """A context to run one time-limited check in, with its own connection to the same server. A check given up at its
    limit keeps running in its thread; on a shared connection it broke the transactions of the next model's check, which
    then read as a failing query (a false DIFFERS). Yields (context, give_up): call give_up() when the limit passed, and
    the abandoned check runs no further query."""
    st = _ACTIVE.get()
    if not st or st.get("local") or not st.get("url"):
        yield contextvars.copy_context(), lambda: None
        return
    own = dict(st, con=_connect(st["url"]))
    token = _ACTIVE.set(own)
    ctx = contextvars.copy_context()
    _ACTIVE.reset(token)
    try:
        yield ctx, lambda: own.__setitem__("given_up", True)
    finally:
        if not own.get("given_up"):   # an abandoned check still holds it; it is closed when that thread ends
            own["con"].close()


def _qi(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def column_type(table: str, column: str, kind: str) -> str:
    st = _ACTIVE.get() or {}
    given = (st.get("declared") or {}).get(table.lower(), {}).get(column.lower())
    if given and _SAFE_TYPE.match(given.strip()):
        return given.strip()
    return KIND_TYPES.get(kind, "TEXT")


_INT_LIMITS = {"smallint": 2 ** 15, "int2": 2 ** 15, "integer": 2 ** 31, "int": 2 ** 31, "int4": 2 ** 31}


def fit_declared(inputs: list, schema) -> None:
    """Change generated values, in place, to ones the declared column types can hold. Without this every row with one
    value out of range (32768 in a smallint) makes the whole input unloadable, and it is then never compared."""
    declared = (_ACTIVE.get() or {}).get("declared") or {}
    fits: dict = {}
    for t, cols in schema.items():
        for c in cols:
            fit = _fitter((declared.get(t.lower(), {}).get(c.lower()) or "").strip().lower())
            if fit:
                fits[(t, c)] = fit
    if not fits:
        return
    for inp in inputs:
        for (t, c), fit in fits.items():
            for row in inp.tables.get(t, []):
                if row.get(c) is not None:
                    row[c] = fit(row[c])


def _fitter(declared: str):
    import re
    from decimal import Decimal
    if declared in _INT_LIMITS:
        top = _INT_LIMITS[declared]
        return lambda v: max(-top, min(top - 1, v)) if type(v) is int else v
    m = re.match(r"(?:numeric|decimal)\s*\(\s*(\d+)\s*(?:,\s*(\d+)\s*)?\)$", declared)
    if m:
        scale = int(m.group(2) or 0)
        top = Decimal(10) ** (int(m.group(1)) - scale) - Decimal(1).scaleb(-scale)
        return lambda v: (type(v)(max(-top, min(top, Decimal(str(v))))) if abs(Decimal(str(v))) > top else v) \
            if isinstance(v, (int, float, Decimal)) and not isinstance(v, bool) else v
    m = re.match(r"(?:var)?(?:char|character)(?: varying)?\s*(?:\(\s*(\d+)\s*\))?$", declared)
    if m and (m.group(1) or declared in ("char", "character")):
        width = int(m.group(1) or 1)
        return lambda v: v[:width] if isinstance(v, str) else v
    return None


def _query_only(cur, sql: str) -> None:
    """Run the project's SQL so that it cannot change the database: the transaction turns read-only (temporary tables
    stay usable) and only one statement is accepted, so it cannot commit and go on."""
    cur.execute("SET LOCAL transaction_read_only = on")
    cur.execute(sql, prepare=True)


def output_columns(sql: str, schema: dict[str, dict[str, str]]) -> list[tuple[str, str]]:
    """(name, Postgres type) of each column `sql` returns, over empty TEMP tables of this schema."""
    con = _ACTIVE.get()["con"]
    try:
        with con.cursor() as cur:
            for t, cols in schema.items():
                defs = ", ".join(f"{_qi(c)} {column_type(t, c, k)}" for c, k in cols.items())
                cur.execute(f"CREATE TEMP TABLE {_qi(t)} ({defs}) ON COMMIT DROP")
            _query_only(cur, sql)
            return [(d[0].lower(), f"{_type_name(con, d.type_code)}({d.precision},{d.scale})") for d in cur.description]
    finally:
        con.rollback()


def execute(sql: str, schema: dict[str, dict[str, str]], tables: dict[str, list[tuple]]) -> Table:
    """Load `tables` into TEMP tables named as in `schema`, run `sql` as written, roll everything back."""
    st = _ACTIVE.get()
    if st is None:
        raise RuntimeError("pgrun.execute called outside pgrun.engine")
    if st.get("local"):
        return _execute_local(st, sql, schema, tables)
    if st.get("given_up"):
        raise RuntimeError("the time limit of this check passed")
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
            _query_only(cur, sql)
            cols = [d[0].lower() for d in (cur.description or [])]
            return Table(cols, [tuple(r) for r in cur.fetchall()])
    finally:
        con.rollback()
