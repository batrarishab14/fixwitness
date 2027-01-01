"""Postgres JSON path operators (#>>, #>) run on DuckDB (seen in Fivetran packages' json_parse on Postgres)."""
import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fixwitness import sqlequiv as q  # noqa: E402
from fixwitness.sql import _connect  # noqa: E402


@pytest.mark.needs("duckdb")
def test_hash_arrow_arrow_reads_nested_key_and_array_index():
    con = _connect("duckdb")
    j = '{"a": {"b": "x"}, "c": [{"d": "y"}]}'
    assert con.execute(f"select jsonb_extract_scalar('{j}', '{{a,b}}'), jsonb_extract_scalar('{j}', '{{c,0,d}}'), "
                       f"jsonb_extract_scalar('{j}', '{{a,zz}}')").fetchone() == ("x", "y", None)


@pytest.mark.needs("duckdb", "sqlglot")
def test_sql_equiv_runs_postgres_json_path_query():
    schema = {"t": {"id": "integer", "message_data": "text"}}
    old = "select id, message_data::json #>> '{status}' as s from t"
    new = "select id, message_data::json #>> '{state}' as s from t"
    rec = q.check_equivalence(old, new, schema, "postgres", "postgres", 80, 1)
    assert rec["verdict"] in ("different", "equivalent")   # it runs; main errors on every input
