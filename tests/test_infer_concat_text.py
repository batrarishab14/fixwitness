import pytest
from fixwitness.standalone import infer_sql_schema, verify_sql

SQL = "select 1 as x from a join b on a.client_id = b.client_id where a.client_id || '-' || b.sid <> ''"


@pytest.mark.needs("sqlglot")
def test_a_concatenated_column_is_text_even_when_its_name_looks_like_an_id():
    schema, _ = infer_sql_schema(SQL, SQL, dialect="bigquery")
    assert schema["a"]["client_id"] == "text" and schema["b"]["client_id"] == "text"


@pytest.mark.needs("duckdb", "sqlglot")
def test_a_flipped_join_condition_is_seen():
    rec = verify_sql(SQL, SQL.replace("a.client_id = b.client_id", "a.client_id <> b.client_id"), dialect="bigquery")
    assert rec["status"] == "FAIL_DIVERGENCE", rec
