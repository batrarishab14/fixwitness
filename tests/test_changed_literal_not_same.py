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
