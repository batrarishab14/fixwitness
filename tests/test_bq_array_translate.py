import unittest

import pytest
from fixwitness.standalone import verify_sql

SCH = "CREATE TABLE t (id INT, arr INT[]);"


def v(o, n):
    return verify_sql(o, n, SCH, "bigquery")


class BigQueryArrayTranslation(unittest.TestCase):
    @pytest.mark.needs("duckdb", "sqlglot")
    def test_unnest_diverges_is_a_verdict_and_labelled_translated(self):
        r = v("select id, x from t, unnest(arr) x", "select id, x from t, unnest(arr) x where x > 1")
        self.assertEqual(r["status"], "FAIL_DIVERGENCE")
        self.assertTrue(any(n.startswith("translated, not run on BigQuery") for n in r["notes"]))

    @pytest.mark.needs("duckdb", "sqlglot")
    def test_left_join_unnest_keeps_empty_array_rows(self):
        r = v("select id, x from t left join unnest(arr) x", "select id, x from t, unnest(arr) x")
        self.assertEqual(r["status"], "FAIL_DIVERGENCE")

    def test_no_difference_found_over_unnest_is_not_a_pass(self):
        r = v("select id, x from t, unnest(arr) x where x = 1 and id > 3", "select id, x from t, unnest(arr) x where x = 1 and id >= 3")
        self.assertNotEqual(r["status"], "PASS")

    @pytest.mark.needs("duckdb", "sqlglot")
    def test_with_offset_counts_from_zero(self):
        import duckdb, sqlglot
        from fixwitness.sql import shift_unnest_offsets
        tree = sqlglot.parse_one("select x, o from unnest(['a','b']) x with offset as o order by o", read="bigquery")
        self.assertTrue(shift_unnest_offsets(tree))
        self.assertEqual(duckdb.connect().execute(tree.sql(dialect="duckdb")).fetchall(), [("a", 0), ("b", 1)])
        r = v("select id, o from t, unnest(arr) x with offset o", "select id, o from t, unnest(arr) x with offset o where o > 0")
        self.assertEqual(r["status"], "FAIL_DIVERGENCE")
        self.assertIn("(__fw_off_o - 1)", r["repro_sql"])   # the repro replays the shifted query

    @pytest.mark.needs("sqlglot")
    def test_with_offset_unsafe_names_stay_unsure(self):
        q = "select id, x from t, unnest(arr) x with offset id"          # offset name is also a column
        self.assertEqual(v(q, q + " where 1 = 1")["status"], "UNSURE")
        o = "select x, o from t, unnest(arr) x with offset o"
        n = "select x, o + 1 as o from t, unnest(arr) x with offset o"   # select alias with the same name
        self.assertEqual(v(o, n)["status"], "UNSURE")

    @pytest.mark.needs("sqlglot")
    def test_array_agg_and_oob_offset_stay_unsure(self):
        self.assertEqual(v("select array_agg(id) a from t", "select array_agg(id) a from t")["status"], "UNSURE")
        self.assertEqual(v("select arr[offset(0)] a from t", "select arr[offset(1)] a from t")["status"], "UNSURE")

    @pytest.mark.needs("sqlglot")
    def test_other_dialects_unchanged(self):
        r = verify_sql("select id, x from t, unnest(arr) x", "select id, x from t, unnest(arr) x where x > 1", SCH, "snowflake")
        self.assertEqual(r["status"], "UNSURE")


if __name__ == "__main__":
    unittest.main()
