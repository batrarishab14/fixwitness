import pytest

from fixwitness.sqlequiv import Input, _null_param_inputs
from fixwitness.standalone import _normalize_queries, verify_sql

SQL = "select * from t where if(cast(@date as date) is null, active_date < current_date - 7, active_date = @date)"


@pytest.mark.needs("duckdb", "sqlglot")
@pytest.mark.parametrize("sql", [
    SQL,
    "select * from t where active_date < coalesce(cast(@date as date), current_date - 7)",
])
def test_a_change_in_the_missing_parameter_branch_is_seen(sql):
    rec = verify_sql(sql, sql.replace("active_date < ", "active_date <= "), dialect="bigquery")
    assert rec["status"] == "FAIL_DIVERGENCE", rec


@pytest.mark.needs("duckdb", "sqlglot")
def test_a_parameter_nobody_tests_for_null_is_never_null():
    sql = "select id from t where d = @run_date"
    rec = verify_sql(sql, sql, dialect="bigquery")
    assert rec["status"] == "PASS" and "NULL" not in str(rec.get("detail")), rec
    old, _, _, _ = _normalize_queries(sql, sql, "bigquery")
    some = [Input("typical rows", {"fw_query_params": [{"run_date": "2024-01-01"}], "t": []})]
    assert _null_param_inputs(some, (old, old), "bigquery") == []
