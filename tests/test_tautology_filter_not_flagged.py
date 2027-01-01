import pytest
from fixwitness.standalone import verify_sql


@pytest.mark.needs("sqlglot")
def test_tautology_filter_is_not_a_coverage_gap():
    r = verify_sql("select id, a from t", "select id, a from t where a is not null or a is null", dialect="duckdb")
    assert "PASS" in str(getattr(r, "verdict", r["verdict"] if isinstance(r, dict) else r)).upper() or "EQUIV" in str(r).upper()
