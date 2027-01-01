"""Inputs and settings that could make two different queries read as the same."""
import pytest
import shutil
import unittest
from pathlib import Path

from fixwitness import sqlequiv
from fixwitness.pgverify import verify_postgres

try:
    import psycopg  # noqa: F401
    from fixwitness import pglocal
    pglocal.find_bin()
    HAVE_PG = True
except Exception:
    HAVE_PG = False


class NanAndDecimals(unittest.TestCase):
    @pytest.mark.needs("duckdb", "sqlglot")
    def test_nan_is_not_null(self):
        r = sqlequiv.check_equivalence(
            "select id, x from t", "select id, case when x is null then cast('NaN' as double) else x end as x from t",
            {"t": {"id": "integer", "x": "number"}})
        self.assertEqual(r["verdict"], "different")

    @pytest.mark.needs("duckdb", "sqlglot")
    def test_a_value_between_two_integers_is_tried_on_a_decimal_column(self):
        r = sqlequiv.check_equivalence("select id from t where amt > 40", "select id from t where amt >= 41",
                                       {"t": {"id": "integer", "amt": "number"}})
        self.assertEqual(r["verdict"], "different")


@unittest.skipUnless(HAVE_PG, "needs initdb/pg_ctl and psycopg")
class PostgresHoles(unittest.TestCase):
    def verdict(self, old, new, schema=None):
        return verify_postgres(old, new, schema)["status"]

    def test_declared_numeric_scale_zero_is_not_loaded_as_bigint(self):
        schema = "create table t(id int, amt numeric(10,0));"
        self.assertEqual(self.verdict("select id from t where amt/4 = 2", "select id from t where amt >= 8 and amt <= 11",
                                      schema), "FAIL_DIVERGENCE")

    def test_declared_char_keeps_its_padding(self):
        schema = "create table t(id int, c char(5));"
        self.assertNotEqual(self.verdict("select id, coalesce(c,'') || 'x' q from t",
                                         "select id, concat(coalesce(c,''),'x') q from t", schema), "PASS")

    def test_a_type_that_cannot_be_made_is_refused_only_when_a_query_can_see_it(self):
        schema = "create table w(id int, j jsonb, n int);"
        self.assertEqual(self.verdict("select * from w", "select w.* from w", schema), "UNSURE")
        self.assertEqual(self.verdict("select id, n from w where n > 1", "select id, n from w where n >= 2", schema), "PASS")

    def test_a_pass_must_hold_in_another_time_zone(self):
        schema = "create table v(id int, at timestamptz);"
        self.assertEqual(self.verdict("select id from v where at >= timestamptz '2024-06-15 12:30:00+00'",
                                      "select id from v where at >= timestamptz '2024-06-15 12:30:00'", schema), "UNSURE")

    def test_a_pass_must_hold_under_another_collation(self):
        schema = "create table u(id int, s text);"
        self.assertEqual(self.verdict("select min(s) q from u", 'select min(s collate "C") q from u', schema), "UNSURE")

    def test_guessed_integer_must_also_hold_as_a_decimal(self):
        self.assertEqual(self.verdict("select id from t2 where n = 1 or n = 2",
                                      "select id from t2 where n >= 1 and n <= 2"), "UNSURE")

    def test_guessed_date_must_also_hold_as_a_timestamp(self):
        self.assertEqual(self.verdict(
            "select id from t3 where order_date >= date '2024-01-01' and order_date <= date '2024-01-31'",
            "select id from t3 where order_date >= date '2024-01-01' and order_date < date '2024-02-01'"), "UNSURE")

    def test_templating_inside_a_comment_is_not_ignored(self):
        schema = "create table t(id int);"
        self.assertEqual(self.verdict("select id from t -- {{ a }}", "select id from t -- {{ b }}", schema), "UNSURE")
        self.assertEqual(self.verdict("select id from t -- one", "select id from t -- two", schema), "PASS")


if __name__ == "__main__":
    unittest.main()
