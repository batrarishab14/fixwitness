"""dbt-impact --warehouse-rules (fixwitness.whrules): Snowflake and BigQuery rules emulated on DuckDB."""
import importlib.util
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
HAVE = all(importlib.util.find_spec(m) is not None for m in ("sqlglot", "duckdb"))


@unittest.skipUnless(HAVE, "needs sqlglot and duckdb")
class Rules(unittest.TestCase):
    def run_sql(self, sql, dialect, tables, schema):
        from fixwitness import sqlequiv, whrules
        with whrules.emulating(dialect):
            return sqlequiv._run(sql, dialect, schema, tables)

    def test_off_by_default(self):
        from fixwitness import whrules
        self.assertEqual(whrules.rewrite("SELECT a / b FROM t"), "SELECT a / b FROM t")
        self.assertFalse(whrules.rows_reversed())

    def test_zero_divisor_raises_like_the_warehouse(self):
        schema = {"t": {"a": "integer", "b": "integer"}}
        r = self.run_sql("SELECT a / b AS q FROM t", "snowflake", {"t": [{"a": 1, "b": 0}]}, schema)
        self.assertEqual(r[0], "error")
        r = self.run_sql("SELECT a / b AS q FROM t", "snowflake", {"t": [{"a": 1, "b": 2}]}, schema)
        self.assertEqual(r[0], "ok")

    def test_literal_divisor_is_not_guarded(self):
        from fixwitness import whrules
        with whrules.emulating("snowflake"):
            self.assertEqual(whrules.rewrite("SELECT a / 100.0 FROM t"), "SELECT a / 100.0 FROM t")

    def test_bigquery_int64_sum_overflow_raises(self):
        schema = {"t": {"a": "integer"}}
        rows = {"t": [{"a": 9223372036854775807}, {"a": 5}]}
        self.assertEqual(self.run_sql("SELECT SUM(a) AS s FROM t", "bigquery", rows, schema)[0], "error")
        self.assertEqual(self.run_sql("SELECT SUM(a) AS s FROM t", "bigquery", {"t": [{"a": 2}, {"a": 5}]}, schema)[0], "ok")
        # Snowflake numbers are NUMBER(38,0): no INT64 rule
        self.assertEqual(self.run_sql("SELECT SUM(a) AS s FROM t", "snowflake", rows, schema)[0], "ok")

    def test_reversed_rows_break_ties_the_other_way(self):
        from fixwitness import sqlequiv, whrules
        schema = {"t": {"g": "integer", "k": "integer", "v": "integer"}}
        rows = {"t": [{"g": 1, "k": 1, "v": 10}, {"g": 1, "k": 1, "v": 20}]}
        sql = "SELECT v FROM t QUALIFY ROW_NUMBER() OVER (PARTITION BY g ORDER BY k) = 1"
        a = sqlequiv._run(sql, "snowflake", schema, rows)
        with whrules.reversed_rows():
            b = sqlequiv._run(sql, "snowflake", schema, rows)
        self.assertNotEqual(a[1].rows, b[1].rows)

    def test_liftable_reasons(self):
        from fixwitness import standalone, whrules
        self.assertTrue(whrules.liftable(whrules.QUALIFY_REASON, "snowflake"))
        self.assertTrue(whrules.liftable(standalone._NULL_ORDER_REASON, "bigquery"))
        self.assertFalse(whrules.liftable("integer division: the result type of `/` on integers differs between engines",
                                          "snowflake"))
        self.assertFalse(whrules.liftable("JSONExtract: array/JSON semantics differ between engines", "bigquery"))

    def test_judge_two_orders(self):
        from fixwitness import whrules
        same, diff = {"status": "SAME"}, {"status": "DIFFERS", "reason": "x"}
        self.assertEqual(whrules.judge_two_orders(same, same)["status"], "SAME")
        self.assertEqual(whrules.judge_two_orders(diff, diff)["status"], "DIFFERS")
        mixed = whrules.judge_two_orders(same, diff)
        self.assertEqual((mixed["status"], mixed["reason_code"]), ("UNVERIFIED", "TIE_ORDER"))

    def test_exact_decimal_to_float_is_a_type_change(self):
        from fixwitness import whrules
        schema = {"items": {"order_id": "integer", "price": "number", "qty": "integer"}}
        msg = whrules.exact_float_change("SELECT order_id, SUM(CAST(price AS NUMERIC) * qty) AS revenue FROM items GROUP BY order_id",
                                         "SELECT order_id, SUM(price * qty) AS revenue FROM items GROUP BY order_id",
                                         schema, "bigquery", 7)
        self.assertIsNotNone(msg)
        self.assertIn("revenue", msg)
        self.assertIsNone(whrules.exact_float_change("SELECT order_id, qty FROM items", "SELECT order_id, qty FROM items",
                                                     schema, "bigquery", 7))


if __name__ == "__main__":
    unittest.main()
