import pytest
from fixwitness.standalone import verify_sql

OLD = """SELECT *, CASE WHEN level = 'ERROR' THEN 'failure' ELSE 'other' END AS cat FROM logs"""
NEW = """SELECT *, CASE
  WHEN message LIKE 'Not enough clients%' AND message LIKE '%has 0 non-null%'
       AND ts >= '2026-10-20' AND ts < '2026-10-30'
    THEN 'skipped'
  WHEN level = 'ERROR' THEN 'failure' ELSE 'other' END AS cat FROM logs"""


@pytest.mark.needs("duckdb", "sqlglot")
def test_two_like_patterns_and_a_date_range_in_one_new_condition_are_exercised():
    r = verify_sql(OLD, NEW, dialect="bigquery")
    assert r["verdict"] == "different"


@pytest.mark.needs("duckdb", "sqlglot")
def test_unchanged_like_condition_is_not_a_difference():
    r = verify_sql(NEW, NEW, dialect="bigquery")
    assert r["verdict"] == "equivalent"
