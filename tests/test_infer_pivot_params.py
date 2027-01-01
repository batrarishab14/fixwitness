import pytest

from fixwitness.standalone import InferenceError, _normalize_queries, infer_sql_schema, verify_sql

UNPIVOT_OLD = "select distinct id, k from t unpivot(v for k in (a, b)) where v"
UNPIVOT_NEW = "select distinct id, k from t unpivot(v for k in (a, b, c)) where v"


@pytest.mark.needs("sqlglot")
def test_unpivot_is_never_passed_on_an_inferred_schema():
    rec = verify_sql(UNPIVOT_OLD, UNPIVOT_NEW, dialect="bigquery")
    assert rec["status"] == "NEEDS_SCHEMA", rec
    assert "UNPIVOT" in rec["detail"]


@pytest.mark.needs("sqlglot")
@pytest.mark.parametrize("sql", [
    "select * from t pivot(sum(v) for k in ('a', 'b'))",
    "with c as (select id, k from t unpivot(v for k in (a as 'x', b as 'y'))) select id from c",
])
def test_pivot_shapes_need_a_schema(sql):
    with pytest.raises(InferenceError, match="PIVOT"):
        infer_sql_schema(sql, sql, dialect="snowflake")


@pytest.mark.needs("duckdb", "sqlglot")
def test_unpivot_with_a_given_schema_finds_the_change():
    schema = "create table t (id int64, a bool, b bool, c bool);"
    rec = verify_sql(UNPIVOT_OLD, UNPIVOT_NEW, schema_text=schema, dialect="bigquery")
    assert rec["status"] == "FAIL_DIVERGENCE", rec


@pytest.mark.needs("sqlglot")
def test_parameter_projected_through_a_cte_is_not_read_as_a_struct_field():
    sql = "with a as (select date(@run_date) as d, id from t), b as (select d, id from a) select d from b group by d"
    old, new, _, why = _normalize_queries(sql, sql, "bigquery")
    assert why is None
    schema, _ = infer_sql_schema(old, new, dialect="bigquery")
    assert schema["fw_query_params"] == {"run_date": "date"}
    assert set(schema) == {"fw_query_params", "t"}


@pytest.mark.needs("sqlglot")
def test_a_user_alias_with_the_same_name_still_resolves_to_its_table():
    sql = "select t.id from t join u fw_query_params on t.id = fw_query_params.id"
    schema, _ = infer_sql_schema(sql, sql, dialect="bigquery")
    assert set(schema) == {"t", "u"}
