"""A change that needs several columns to take particular values together must not read as the same."""
import pytest

from fixwitness import pglocal, pgverify

pytest.importorskip("psycopg")
pytest.importorskip("sqlglot")

SCHEMA = "create table k(id int, creat double precision, low48 double precision, low7 double precision);"
OLD = """select id, case when creat >= low7 * 3.0 then 3
                        when creat >= 4 and (low48 <= 3.7 or creat >= 1.5 * low7) then 3
                        when creat >= low7 * 1.5 then 1 else 0 end as stage from k"""
NEW = """select id, case when creat >= low7 * 3.0 then 3
                        when creat >= 4 and (creat >= low48 + 0.3 or creat >= 1.5 * low7) then 3
                        when creat >= low7 * 1.5 then 1 else 0 end as stage from k"""


def test_columns_that_move_together_are_found():
    try:
        pglocal.find_bin()
    except pglocal.Unavailable:
        pytest.skip("no PostgreSQL install")
    rec = pgverify.verify_postgres(OLD, NEW, SCHEMA)
    assert rec["status"] != "PASS", rec.get("detail")
