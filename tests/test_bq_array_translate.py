import unittest
from fixwitness.standalone import verify_sql

SCH = "CREATE TABLE t (id INT, arr INT[]);"


def v(o, n):
    return verify_sql(o, n, SCH, "bigquery")


class BigQueryArrayTranslation(unittest.TestCase):
    def test_unnest_diverges_is_a_verdict_and_labelled_translated(self):
        r = v("select id, x from t, unnest(arr) x", "select id, x from t, unnest(arr) x where x > 1")
        self.assertEqual(r["status"], "FAIL_DIVERGENCE")
        self.assertTrue(any(n.startswith("translated, not run on BigQuery") for n in r["notes"]))

    def test_left_join_unnest_keeps_empty_array_rows(self):
        r = v("select id, x from t left join unnest(arr) x", "select id, x from t, unnest(arr) x")
        self.assertEqual(r["status"], "FAIL_DIVERGENCE")

    def test_no_difference_found_over_unnest_is_not_a_pass(self):
        r = v("select id, x from t, unnest(arr) x where x = 1 and id > 3", "select id, x from t, unnest(arr) x where x = 1 and id >= 3")
        self.assertNotEqual(r["status"], "PASS")

    def test_with_offset_stays_unsure(self):
        r = v("select id, o from t, unnest(arr) x with offset o", "select id, o from t, unnest(arr) x with offset o where o > 0")
        self.assertEqual(r["status"], "UNSURE")

    def test_array_agg_and_oob_offset_stay_unsure(self):
        self.assertEqual(v("select array_agg(id) a from t", "select array_agg(id) a from t")["status"], "UNSURE")
        self.assertEqual(v("select arr[offset(0)] a from t", "select arr[offset(1)] a from t")["status"], "UNSURE")

    def test_other_dialects_unchanged(self):
        r = verify_sql("select id, x from t, unnest(arr) x", "select id, x from t, unnest(arr) x where x > 1", SCH, "snowflake")
        self.assertEqual(r["status"], "UNSURE")


if __name__ == "__main__":
    unittest.main()
