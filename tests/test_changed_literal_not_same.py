"""Regression tests."""
from __future__ import annotations

import pytest

pytest.importorskip("duckdb")
pytest.importorskip("sqlglot")

from fixwitness import standalone  # noqa: E402
from fixwitness.sqlequiv import harvest_strings  # noqa: E402

N_LIT = 60


def _udf(extra: str = "") -> str:
    plain = ", ".join(f"'/p{i}/'" for i in range(N_LIT))
    return (
        "CREATE OR REPLACE FUNCTION ds.norm(raw STRING, source STRING) RETURNS STRING AS (\n"
        "  CASE WHEN raw IS NULL THEN NULL\n"
        f"    WHEN source = 'GA4' AND raw IN ({plain}) THEN 'A'\n"
        f"    WHEN source = 'GA4' AND raw IN ('/enterprise/'{extra}) THEN 'Enterprise'\n"
        "    ELSE 'Other' END\n);\n")


def test_changed_literal_comes_first_when_there_are_more_than_the_limit():
    old, new = _udf(), _udf(", '/new-thing/'")
    got = harvest_strings(old, new, dialect="bigquery")
    assert "/new-thing/" in got[:5]
    assert len(got) == 40


def test_same_literals_keep_their_order():
    q = "SELECT CASE WHEN a = 'x' THEN 1 WHEN a = 'y' THEN 2 END FROM t"
    assert harvest_strings(q, q)[:2] == ["x", "y"]


def test_added_udf_literal_is_never_pass():
    rec = standalone.verify_sql(_udf(), _udf(", '/new-thing/'"), None, dialect="bigquery")
    assert rec["verdict"] != "equivalent", rec


def test_added_case_literal_is_still_caught():
    old = "SELECT CASE c WHEN 'a' THEN 1 ELSE 0 END AS r FROM t"
    new = "SELECT CASE c WHEN 'a' THEN 1 WHEN 'zz' THEN 2 ELSE 0 END AS r FROM t"
    rec = standalone.verify_sql(old, new, "CREATE TABLE t (c VARCHAR);")
    assert rec["verdict"] == "different"


def test_added_udf_literal_with_sibling_condition_is_found():
    """The changed literal needs `source = 'GA4'` on the same row; the generator plants both."""
    rec = standalone.verify_sql(_udf(), _udf(", '/new-thing/'"), None, dialect="bigquery")
    assert rec["verdict"] == "different", rec
    row = rec["counterexample"] if "counterexample" in rec else None
    assert "/new-thing/" in str(rec)


def test_same_literal_in_other_branch_does_not_hide_a_new_branch():
    old = ("CREATE FUNCTION f(raw STRING, source STRING) RETURNS STRING AS (CASE WHEN source = 'a' AND raw = 'x' THEN 'A' "
           "WHEN source = 'b' AND raw = 'y' THEN 'B' ELSE 'O' END);")
    new = old.replace("ELSE", "WHEN source = 'b' AND raw = 'x' THEN 'C' ELSE")
    rec = standalone.verify_sql(old, new, None, dialect="bigquery")
    assert rec["verdict"] == "different", rec


def test_added_date_filter_that_filtered_nothing_is_not_pass():
    """ethereum-etl-airflow afd3b34f: `AND TIMESTAMP_TRUNC(block_timestamp, day) > TIMESTAMP('2023-10-29')` added; PASS before."""
    old = "SELECT token_address FROM t WHERE from_address = 'a' AND to_address = 'b' AND value = '0'"
    new = old + " AND TIMESTAMP_TRUNC(block_timestamp, day) > TIMESTAMP('2023-10-29')"
    sch = "CREATE TABLE t (token_address VARCHAR, from_address VARCHAR, to_address VARCHAR, value VARCHAR, block_timestamp TIMESTAMP);"
    rec = standalone.verify_sql(old, new, sch, dialect="bigquery")
    assert rec["verdict"] != "equivalent", rec


def test_added_qualify_that_removed_nothing_is_not_pass():
    """data-infra 987ba6e7: a QUALIFY dedupe added; no input repeated the key, PASS before."""
    old = "SELECT id, k, v FROM t"
    new = "SELECT id, k, v FROM t QUALIFY ROW_NUMBER() OVER (PARTITION BY k ORDER BY v DESC, id) = 1"
    sch = "CREATE TABLE t (id INTEGER, k VARCHAR, v INTEGER);"
    rec = standalone.verify_sql(old, new, sch, dialect="bigquery")
    assert rec["verdict"] != "equivalent", rec
