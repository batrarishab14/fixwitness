import pytest

from fixwitness.standalone import InferenceError, infer_sql_schema, verify_sql

OLD = "with s as (select id, a+0 as b from t where b>10) select id from s"
NEW = "with s as (select id, 0-a as b from t where b>10) select id from s"


@pytest.mark.parametrize("dialect", ["snowflake", "redshift", "databricks", None])
def test_alias_reused_in_where_is_not_invented_as_an_input_column(dialect):
    rec = verify_sql(OLD, NEW, dialect=dialect)
    assert rec["status"] != "PASS", rec


@pytest.mark.needs("sqlglot")
def test_alias_reused_in_the_select_list_needs_a_schema():
    with pytest.raises(InferenceError, match="SELECT alias"):
        infer_sql_schema("select a*2 as b, b+1 as c from t", dialect="snowflake")


@pytest.mark.needs("sqlglot")
def test_bigquery_where_names_an_input_column():
    schema, _ = infer_sql_schema(OLD, NEW, dialect="bigquery")
    assert set(schema["t"]) == {"id", "a", "b"}


@pytest.mark.needs("sqlglot")
@pytest.mark.parametrize("sql", [
    "select id, coalesce(b, 0) as b from t where b > 1",
    "select k, sum(a) as s from t group by k having s > 10",
    "select id, a as renamed from t where a > 1",
])
def test_ordinary_aliases_are_still_inferred(sql):
    schema, _ = infer_sql_schema(sql, sql, dialect="snowflake")
    assert "s" not in schema["t"] and "renamed" not in schema["t"]
