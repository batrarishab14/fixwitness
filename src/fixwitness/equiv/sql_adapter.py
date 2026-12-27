"""SQL adapter: SQLGlot translates each query from its own dialect to DuckDB, DuckDB runs it locally.

Implements `equiv.Adapter`. Two gaps in the core contract are handled here and reported upstream:
  * a SQL query reads several tables, but `Table` has no name and `run` gets a list of tables with no
    way to say which is which. This adapter takes the table names from its schema, in order, so
    `inputs[i]` is the i-th table of the schema. `cases()` returns whole inputs (a list of tables).
  * `make_inputs` is typed as one flat list of tables; here it returns the first generated input only
    when the schema has one table, otherwise use `cases()`.
"""
from __future__ import annotations

import os
import re
import threading
from dataclasses import dataclass
from pathlib import Path

from fixwitness.equiv.adapter import Table
from fixwitness.sql import SqlError, load_tables, prepare, _connect, make_bundle, read_bundle

# core kind (equiv.adapter.KINDS) <-> the kinds fixwitness.sql understands
_FROM_CORE = {"int": "integer", "float": "number", "str": "text", "bool": "boolean", "date": "date",
              "timestamp": "timestamp", "decimal": "number"}
_TO_CORE = {"integer": "int", "number": "float", "text": "str", "boolean": "bool", "date": "date",
            "timestamp": "timestamp"}


class TimeBudgetExceeded(Exception):
    """The wall-clock budget of a check ran out (see `time_budget`); the query in flight was interrupted."""


# monotonic deadline of the running check, or None (no budget). Set only through `time_budget`.
_DEADLINE: float | None = None


class time_budget:
    """`with time_budget(seconds):` queries started after the deadline raise TimeBudgetExceeded, and a query running
    when it passes is interrupted in DuckDB (a join that fans out on generated rows must not hold a check forever).
    None or 0: no budget."""

    def __init__(self, seconds: float | None):
        self.seconds = seconds

    def __enter__(self):
        global _DEADLINE
        import time
        self.prev = _DEADLINE
        _DEADLINE = time.monotonic() + self.seconds if self.seconds and self.seconds > 0 else None
        return self

    def __exit__(self, *exc):
        global _DEADLINE
        _DEADLINE = self.prev


def budget_left() -> float | None:
    import time
    return None if _DEADLINE is None else _DEADLINE - time.monotonic()


@dataclass
class SqlArtifact:
    sql: str
    dialect: str | None
    table: str | None = None  # the one source table, when the query reads exactly one


def to_core_schema(schema: dict[str, dict[str, str]]) -> dict[str, dict[str, str]]:
    return {t: {c: _TO_CORE.get(k, k) for c, k in cols.items()} for t, cols in schema.items()}


def from_core_schema(schema: dict[str, dict[str, str]]) -> dict[str, dict[str, str]]:
    return {t: {c: _FROM_CORE.get(k, k) for c, k in cols.items()} for t, cols in schema.items()}


_EMPTY = "\u0001empty\u0001"


# Opening a DuckDB takes ~12 ms and a check runs the query hundreds of times (old and new, each input), so
# on the planner path nearly all the time went into duckdb.connect. A plain single SELECT cannot change
# anything except the tables this function creates, so for those one connection per thread is reused and
# emptied after each run. Anything else, or any error, gets a fresh connection and drops the pooled one.
_pool = threading.local()
_PLAIN = re.compile(r"\s*(\(|select\b|with\b)", re.I)


def _plain_select(query: str) -> bool:
    return bool(_PLAIN.match(query)) and ";" not in query.strip().rstrip(";")


_SELECTS: dict = {}


def _one_select(con, query: str) -> bool:
    """DuckDB reads the query as one SELECT, so running it cannot change the tables it reads."""
    hit = _SELECTS.get(query)
    if hit is None:
        import duckdb
        try:
            found = con.extract_statements(query)
            hit = len(found) == 1 and found[0].type == duckdb.StatementType.SELECT
        except Exception:
            hit = False
        if len(_SELECTS) >= 256:
            _SELECTS.clear()
        _SELECTS[query] = hit
    return hit


def _drop_tables(con) -> None:
    for (name,) in con.execute("SELECT table_name FROM duckdb_tables()").fetchall():
        con.execute(f'DROP TABLE "{name}"')
    if con.execute("SELECT count(*) FROM duckdb_tables()").fetchone()[0]:
        raise RuntimeError("tables left")


def _take_connection(reuse: bool, loaded: str | None = None):
    """A connection, and whether it already holds the tables `loaded` describes."""
    pooled = getattr(_pool, "con", None) if getattr(_pool, "pid", None) == os.getpid() else None
    held = getattr(_pool, "loaded", None)
    _pool.con = _pool.loaded = None
    if reuse and pooled is not None:
        if loaded is not None and held == loaded:
            return pooled, True
        try:
            if held is not None:
                _drop_tables(pooled)
            return pooled, False
        except Exception:
            pass
    if pooled is not None:
        pooled.close()
    con = _connect("duckdb")
    con.execute("set threads=1")   # a few rows per table: handing work between threads costs more than the query
    return con, False


def _give_back(con, reuse: bool, ok: bool, loaded: str | None = None) -> None:
    """Keep the connection for the next run: with its tables when `loaded` describes them (the other query usually
    reads the same rows next), else emptied."""
    if reuse and ok:
        try:
            if loaded is None:
                _drop_tables(con)
            _pool.con, _pool.pid, _pool.loaded = con, os.getpid(), loaded
            return
        except Exception:
            pass
    con.close()


_PREPARED: dict = {}


def clear_prepared() -> None:
    _PREPARED.clear()


def _prepared(sql: str, dialect: str | None, schema: dict, notes: list | None) -> str:
    """prepare() once per (query, dialect, schema): a check runs the same two queries on hundreds of generated inputs, and
    translating a long dbt model with sqlglot took longer than running it (a 300-line model: ~40 ms a run, a minute in all)."""
    import json
    from fixwitness import semantics
    key = (sql, dialect, json.dumps(schema, sort_keys=True, default=str), semantics.ENABLED)
    hit = _PREPARED.get(key)
    if hit is None:
        added: list = []
        hit = (prepare(sql, "auto", dialect, "duckdb", set(schema), schema, added), added)
        if len(_PREPARED) >= 32:
            _PREPARED.pop(next(iter(_PREPARED)))
        _PREPARED[key] = hit
    if notes is not None:
        notes.extend(n for n in hit[1] if n not in notes)
    return hit[0]


_DATE_PLUS_BIGINT = re.compile(r"[+-]\((DATE, BIGINT|BIGINT, DATE)\)")


def _days_as_int32(query: str, schema: dict) -> str:
    """The query with integer columns that are added to or taken from something cast to INTEGER: DuckDB has
    DATE + INTEGER but no DATE + BIGINT, and integer columns load as BIGINT. A count of days too large for any date
    becomes NULL, in the old query and the new one alike."""
    import sqlglot
    from sqlglot import exp
    whole = {c.lower() for cols in schema.values() for c, k in cols.items() if k == "integer"}
    tree = sqlglot.parse_one(query, read="duckdb")
    for node in list(tree.find_all(exp.Add, exp.Sub)):
        for side in ("this", "expression"):
            operand = node.args[side]
            first = operand if isinstance(operand, exp.Column) else (
                operand.this if isinstance(operand, exp.Coalesce) else None)
            if isinstance(first, exp.Column) and first.name.lower() in whole:
                text = operand.sql("duckdb")
                node.set(side, sqlglot.parse_one(
                    f"CAST(CASE WHEN {text} BETWEEN -1000000 AND 1000000 THEN {text} END AS INTEGER)", read="duckdb"))
    return tree.sql("duckdb")


_NARROW: set = set()   # queries whose integer columns are created as INTEGER


def execute(sql: str, dialect: str | None, schema: dict[str, dict[str, str]], tables: dict[str, list[tuple]],
            notes: list | None = None) -> Table:
    """_execute, again with 32-bit integer columns when DuckDB cannot add a 64-bit one to a DATE (an `integer` kind
    does not say how wide the column is, and `date + payment_terms_days` only exists for INTEGER)."""
    if (sql, dialect) not in _NARROW:
        try:
            return _execute(sql, dialect, schema, tables, notes)
        except Exception as exc:
            if "(DATE, BIGINT)" not in str(exc) and "(BIGINT, DATE)" not in str(exc):
                raise
            _NARROW.add((sql, dialect))
    return _execute(sql, dialect, schema, tables, notes, "int32")


def _execute(sql: str, dialect: str | None, schema: dict[str, dict[str, str]], tables: dict[str, list[tuple]],
             notes: list | None = None, integers: str = "integer") -> Table:
    """Run one query on DuckDB over the given tables and return native (typed) results.
    Raises SqlError if the query cannot be read or translated, another exception if it fails to run."""
    import csv
    import io
    texts = {}
    for t, cols in schema.items():
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(list(cols))
        nested_at = {i for i, k in enumerate(cols.values()) if k.startswith("nested:")}
        for row in tables.get(t, []):
            # CSV cannot tell '' from NULL, so '' goes in as a marker and is restored after loading.
            # Container values are written by the UPDATE below, so their CSV cell stays empty (NULL)
            w.writerow(["" if v is None or i in nested_at else _EMPTY if v == "" else
                        ("true" if v is True else "false" if v is False else v) for i, v in enumerate(row)])
        texts[t] = buf.getvalue()
    # STRUCT and LIST columns (kind "nested:<DDL>") load as NULL text first, then get their exact type and values
    nested = {(t, c): k for t, cols in schema.items() for c, k in cols.items() if k.startswith("nested:")}
    flat = {t: {c: ("text" if k.startswith("nested:") else k) for c, k in cols.items()} for t, cols in schema.items()}
    types = {t: {c: integers if k == "integer" else k for c, k in cols.items()} for t, cols in flat.items()}
    query = _prepared(sql, dialect, schema, notes)
    from fixwitness import whrules
    query = whrules.rewrite(query)   # no-op unless dbt-impact --warehouse-rules is checking a Snowflake/BigQuery model
    reuse = _plain_select(query)
    # what the tables hold, exactly: columns in order with their types, and every row with its value types (1 is not True).
    # Not kept under a time budget: a late interrupt could reach the next query.
    key = None
    if reuse and budget_left() is None:
        key = repr((integers, [(t, list(cols.items()), tables.get(t, [])) for t, cols in schema.items()]))
    con, held = _take_connection(reuse, key)
    if key is not None and not _one_select(con, query):
        key = None
        if held:
            _drop_tables(con)
            held = False
    ok = False
    try:
        if not held:
            load_tables(con, "duckdb", texts, types)
        for (t, c), k in ({} if held else nested).items():
            con.execute(f'ALTER TABLE "{t}" ALTER "{c}" SET DATA TYPE {k[len("nested:"):]}')
            ci = list(schema[t]).index(c)
            for i, row in enumerate(tables.get(t, [])):
                con.execute(f'UPDATE "{t}" SET "{c}" = ? WHERE rowid = ?', [row[ci], i])
        for t, cols in ({} if held else schema).items():
            for i, (c, k) in enumerate(cols.items()):
                if k in ("text", "str", "string") and any(row[i] == "" for row in tables.get(t, [])):
                    con.execute(f'UPDATE "{t}" SET "{c}" = \'\' WHERE "{c}" = \'{_EMPTY}\'')
        left = budget_left()
        if left is not None and left <= 0:
            raise TimeBudgetExceeded()
        timer = threading.Timer(left, con.interrupt) if left is not None else None
        if timer is not None:
            timer.start()
        try:
            try:
                cur = con.execute(query)
            except Exception as exc:
                if not _DATE_PLUS_BIGINT.search(str(exc)):
                    raise
                cur = con.execute(_days_as_int32(query, schema))
            cols = [d[0].lower() for d in (cur.description or [])]
            result = Table(cols, [tuple(r) for r in cur.fetchall()])
        except Exception as exc:
            if timer is not None and type(exc).__name__ == "InterruptException":
                raise TimeBudgetExceeded() from exc
            raise
        finally:
            if timer is not None:
                timer.cancel()
        ok = True
        return result
    finally:
        _give_back(con, reuse, ok, key)


def output_columns(sql: str, dialect: str | None, schema: dict[str, dict[str, str]]) -> list[tuple[str, str]]:
    """(name, DuckDB type) of each column the query returns, in order, over empty tables of this schema."""
    flat = {t: {c: ("text" if k.startswith("nested:") else k) for c, k in cols.items()} for t, cols in schema.items()}
    con = _connect("duckdb")
    try:
        load_tables(con, "duckdb", {t: ",".join(f'"{c.replace(chr(34), chr(34) * 2)}"' for c in cols) + "\n"
                                    for t, cols in flat.items()}, flat)
        for t, cols in schema.items():
            for c, k in cols.items():
                if k.startswith("nested:"):
                    con.execute(f'ALTER TABLE "{t}" ALTER "{c}" SET DATA TYPE {k[len("nested:"):]}')
        query = _prepared(sql, dialect, schema, None)
        return [(r[0].lower(), r[1]) for r in con.execute("DESCRIBE " + query.strip().rstrip(";")).fetchall()]
    finally:
        con.close()


def source_tables(sql: str, dialect: str | None) -> dict[str, None]:
    """Names of the real tables a query reads (CTEs excluded), in order."""
    try:
        import sqlglot
        from sqlglot import exp
        tree = sqlglot.parse_one(sql.strip().rstrip(";"), read=dialect)
    except Exception:
        return {}
    ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    return {t.name: None for t in tree.find_all(exp.Table) if t.name and t.name.lower() not in ctes}


def infer_columns(sql: str, dialect: str | None, table: str) -> dict[str, str]:
    """Guess a kind per referenced column: arithmetic/SUM/AVG/ordering against a number -> float, date
    functions or date literals -> date, everything else -> str."""
    import sqlglot
    from sqlglot import exp
    tree = sqlglot.parse_one(sql.strip().rstrip(";"), read=dialect)
    # names defined by `expr AS name` (not a plain column re-named to itself) are outputs, not inputs
    aliases = {a.alias for a in tree.find_all(exp.Alias) if not (isinstance(a.this, exp.Column) and a.this.name == a.alias)}
    kinds: dict[str, str] = {}
    for col in tree.find_all(exp.Column):
        name = col.name
        if name in aliases:
            continue
        kind = "str"
        node, parent = col, col.parent
        while isinstance(parent, (exp.Paren, exp.Neg)):
            node, parent = parent, parent.parent
        if isinstance(parent, (exp.Sum, exp.Avg)):
            kind = "float"
        elif isinstance(parent, (exp.Add, exp.Sub, exp.Mul, exp.Div, exp.Mod)):
            kind = "float"
        elif isinstance(parent, (exp.GT, exp.GTE, exp.LT, exp.LTE, exp.EQ, exp.NEQ)):
            other = parent.args.get("expression") if parent.args.get("this") is node else parent.args.get("this")
            if isinstance(other, exp.Literal) and not other.is_string:
                kind = "float"
            elif isinstance(other, exp.Literal) and other.is_string and len(other.name) == 10 and other.name[4] == "-":
                kind = "date"
        elif isinstance(parent, (exp.DateAdd, exp.DateSub, exp.DateTrunc, exp.DateDiff, exp.TsOrDsAdd, exp.Extract, exp.Year, exp.Month)):
            kind = "date"
        if name not in kinds or kinds[name] == "str":
            kinds[name] = kind
    return kinds


class SqlAdapter:
    name = "sql"

    def __init__(self, schema: dict[str, dict[str, str]] | None = None, dialect: str | None = None, seed: int = 1337):
        """schema: {table: {column: core kind}} (see equiv.adapter.KINDS). dialect: a sqlglot dialect, else
        $FIXWITNESS_SQL_DIALECT, else detected per file from words only one dialect has, else the engine's own."""
        self.schema = from_core_schema(schema) if schema else {}
        self.dialect = dialect or os.environ.get("FIXWITNESS_SQL_DIALECT") or None
        self.seed = seed
        self._table: str | None = None

    def detect(self, path: str) -> bool:
        return Path(path).suffix.lower() == ".sql"

    def load(self, path: str, side: str) -> SqlArtifact:
        if side not in ("before", "after"):
            raise ValueError("side is 'before' or 'after'")
        sql = Path(path).read_text(encoding="utf-8")
        dialect = self.dialect
        if dialect is None:
            from fixwitness.dialect import detect_from_sql
            dialect = detect_from_sql([sql])[0]
        tables = source_tables(sql, dialect)
        art = SqlArtifact(sql, dialect, next(iter(tables)) if len(tables) == 1 else None)
        if art.table:
            self._table = art.table
        return art

    def infer_schema(self, artifact: SqlArtifact) -> dict[str, str]:
        """{column: kind} for a query over one table, from how each column is used. Heuristic; the kinds
        are reported with the result. {} when the query reads several tables (pass a schema)."""
        if not artifact.table:
            return {}
        return infer_columns(artifact.sql, artifact.dialect, artifact.table)

    def cases(self, n: int) -> list[list[Table]]:
        from fixwitness.sqlequiv import generate_inputs
        out = []
        for inp in generate_inputs(self.schema, self.seed, n):
            out.append([Table(list(cols), [tuple(r[c] for c in cols) for r in inp.tables.get(t, [])])
                        for t, cols in self.schema.items()])
        return out

    def make_inputs(self, schema: dict, sample: Table | None, n: int) -> list[Table]:
        if schema and all(isinstance(v, dict) for v in schema.values()):
            self.schema = from_core_schema(schema)
        elif schema:  # flat {column: kind}: the single table this adapter was given, else one named "input"
            name = self._table or (next(iter(self.schema)) if len(self.schema) == 1 else "input")
            self.schema = {name: {c: _FROM_CORE[k] for c, k in schema.items()}}
        if len(self.schema) != 1:
            raise ValueError("make_inputs returns one table per input; this schema has several tables, use cases()")
        return [case[0] for case in self.cases(max(n, 50))]  # edge cases are the point: never fewer than 50

    def run(self, artifact: SqlArtifact, inputs: list[Table]) -> Table:
        names = list(self.schema)
        if not names and len(inputs) == 1 and artifact.table:  # engine path: no schema given up front
            self.schema = {artifact.table: {c: "text" for c in inputs[0].columns}}
            names = [artifact.table]
        if len(inputs) != len(names):
            raise ValueError(f"expected {len(names)} tables ({', '.join(names)}), got {len(inputs)}")
        return execute(artifact.sql, artifact.dialect, self.schema, {n: t.rows for n, t in zip(names, inputs)})
