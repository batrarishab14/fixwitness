"""SQL adapter: SQLGlot translates each query from its own dialect to DuckDB, DuckDB runs it locally.

Implements `equiv.Adapter`. Two gaps in the core contract are handled here and reported upstream:
  * a SQL query reads several tables, but `Table` has no name and `run` gets a list of tables with no
    way to say which is which. This adapter takes the table names from its schema, in order, so
    `inputs[i]` is the i-th table of the schema. `cases()` returns whole inputs (a list of tables).
  * `make_inputs` is typed as one flat list of tables; here it returns the first generated input only
    when the schema has one table, otherwise use `cases()`.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from fixwitness.equiv.adapter import Table
from fixwitness.sql import SqlError, load_tables, prepare, _connect, make_bundle, read_bundle

# core kind (equiv.adapter.KINDS) <-> the kinds fixwitness.sql understands
_FROM_CORE = {"int": "integer", "float": "number", "str": "text", "bool": "boolean", "date": "date",
              "timestamp": "timestamp", "decimal": "number"}
_TO_CORE = {"integer": "int", "number": "float", "text": "str", "boolean": "bool", "date": "date",
            "timestamp": "timestamp"}


@dataclass
class SqlArtifact:
    sql: str
    dialect: str | None


def to_core_schema(schema: dict[str, dict[str, str]]) -> dict[str, dict[str, str]]:
    return {t: {c: _TO_CORE[k] for c, k in cols.items()} for t, cols in schema.items()}


def from_core_schema(schema: dict[str, dict[str, str]]) -> dict[str, dict[str, str]]:
    return {t: {c: _FROM_CORE[k] for c, k in cols.items()} for t, cols in schema.items()}


def execute(sql: str, dialect: str | None, schema: dict[str, dict[str, str]], tables: dict[str, list[tuple]]) -> Table:
    """Run one query on DuckDB over the given tables and return native (typed) results.
    Raises SqlError if the query cannot be read or translated, another exception if it fails to run."""
    import csv
    import io
    texts = {}
    for t, cols in schema.items():
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(list(cols))
        for row in tables.get(t, []):
            w.writerow(["" if v is None else ("true" if v is True else "false" if v is False else v) for v in row])
        texts[t] = buf.getvalue()
    types = {t: dict(cols) for t, cols in schema.items()}
    query = prepare(sql, "auto", dialect, "duckdb", set(schema))
    con = _connect("duckdb")
    try:
        load_tables(con, "duckdb", texts, types)
        cur = con.execute(query)
        cols = [d[0].lower() for d in (cur.description or [])]
        return Table(cols, [tuple(r) for r in cur.fetchall()])
    finally:
        con.close()


class SqlAdapter:
    name = "sql"

    def __init__(self, schema: dict[str, dict[str, str]] | None = None, dialect: str | None = None, seed: int = 1337):
        """schema: {table: {column: core kind}} (see equiv.adapter.KINDS)."""
        self.schema = from_core_schema(schema) if schema else {}
        self.dialect = dialect
        self.seed = seed

    def detect(self, path: str) -> bool:
        return Path(path).suffix.lower() == ".sql"

    def load(self, path: str, side: str) -> SqlArtifact:
        if side not in ("before", "after"):
            raise ValueError("side is 'before' or 'after'")
        return SqlArtifact(Path(path).read_text(encoding="utf-8"), self.dialect)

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
            name = next(iter(self.schema)) if len(self.schema) == 1 else "input"
            self.schema = {name: {c: _FROM_CORE[k] for c, k in schema.items()}}
        if len(self.schema) != 1:
            raise ValueError("make_inputs returns one table per input; this schema has several tables, use cases()")
        return [case[0] for case in self.cases(n)]

    def run(self, artifact: SqlArtifact, inputs: list[Table]) -> Table:
        names = list(self.schema)
        if len(inputs) != len(names):
            raise ValueError(f"expected {len(names)} tables ({', '.join(names)}), got {len(inputs)}")
        return execute(artifact.sql, artifact.dialect, self.schema, {n: t.rows for n, t in zip(names, inputs)})
