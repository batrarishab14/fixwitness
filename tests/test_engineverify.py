"""`verify --engine`: the verdict rules, on a stand-in engine; on a real SQL Server when FIXWITNESS_ENGINE_URL is set."""
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

from fixwitness import engineverify, serverdb


class FileEngine(serverdb.Engine):
    """The engine interface over an SQLite file, so the rules are tested without a server."""
    name, driver, port, mark = "sqlite-test", "sqlite3", 1, "?"
    user_name = "u"

    def connect(self):
        return sqlite3.connect(self.database or ":memory:", isolation_level=None)

    def create_space(self):
        handle, self.database = tempfile.mkstemp(suffix=".db")
        os.close(handle)

    def drop_space(self):
        os.unlink(self.database)

    def tables(self, cur):
        cur.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        return [r[0] for r in cur.fetchall()]

    def columns(self, cur, table):
        cur.execute(f"PRAGMA table_info({self.quote(table)})")
        return [(r[1], r[2].lower(), not r[3], None) for r in cur.fetchall()]


SCHEMA = "CREATE TABLE orders (order_id int not null, amount int, status varchar(10));"


def check(old, new, schema=SCHEMA, **more):
    with mock.patch.dict(serverdb.ENGINES, {"sqlite-test": FileEngine}):
        return engineverify.verify_engine(old, new, "sqlite-test", schema, url="x://h", **more)


class Rules(unittest.TestCase):
    def test_a_changed_filter_is_reported_with_rows(self):
        rec = check("SELECT order_id FROM orders WHERE amount > 2", "SELECT order_id FROM orders WHERE amount >= 2")
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE", rec)
        self.assertIn("orders", rec["counterexample"]["tables"])
        self.assertIn("CREATE TABLE", rec["repro_sql"])

    def test_an_equivalent_rewrite_passes(self):
        rec = check("SELECT order_id FROM orders WHERE amount > 2", "SELECT order_id FROM orders WHERE NOT amount <= 2")
        self.assertEqual(rec["status"], "PASS", rec)

    def test_a_script_that_fails_only_on_an_empty_table_is_not_the_same(self):
        rec = check("SELECT CASE WHEN count(*) = 0 THEN json('x') ELSE count(*) END FROM orders",
                    "SELECT count(*) FROM orders")
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE", rec)
        self.assertIn("old script fails", rec["detail"])

    def test_a_changed_column_type_is_not_the_same(self):
        rec = check("CREATE TABLE out1 AS SELECT order_id, CAST(amount AS int) AS a FROM orders",
                    "CREATE TABLE out1 AS SELECT order_id, CAST(amount AS real) AS a FROM orders WHERE 1=1")
        self.assertNotEqual(rec["verdict"], "equivalent", rec)

    def test_output_that_never_varies_is_no_verdict(self):
        rec = check("SELECT 1 AS x FROM orders WHERE status = 'nope' AND status = 'other'",
                    "SELECT 2 AS x FROM orders WHERE status = 'nope' AND status = 'other'")
        self.assertEqual(rec["status"], "UNSURE", rec)

    def test_a_changed_column_that_never_held_a_value_is_not_the_same(self):
        old = "SELECT order_id,\n NULL AS buyer\nFROM orders"
        new = "SELECT order_id,\n (SELECT o.status FROM orders o WHERE o.status = 'x' AND o.status = 'y') AS buyer\nFROM orders"
        rec = check(old, new)
        self.assertEqual(rec["status"], "UNSURE", rec)
        self.assertIn("buyer", rec["detail"])

    def test_a_table_read_from_another_schema_is_not_the_same(self):
        rec = check("SELECT order_id FROM @vocab_schema.orders", "SELECT order_id FROM @cdm_schema.orders")
        self.assertEqual(rec["status"], "UNSURE", rec)
        self.assertIn("different schema", rec["detail"])

    def test_a_missing_parameter_is_asked_for(self):
        rec = check("SELECT @n FROM orders", "SELECT @n + 1 FROM orders")
        self.assertEqual(rec["status"], "NEEDS_INPUT", rec)

    def test_results_that_change_between_runs_are_refused(self):
        rec = check("SELECT random() FROM orders", "SELECT rand() FROM orders")
        self.assertEqual(rec["status"], "UNSURE", rec)

    def test_statements_that_reach_outside_are_refused(self):
        rec = check("SELECT 1", "EXEC xp_cmdshell 'dir'")
        self.assertIn("xp_cmdshell", rec["detail"].lower())


class Text(unittest.TestCase):
    def test_templates_are_filled(self):
        text = "{DEFAULT @v = '5.4'} SELECT * FROM @cdm_schema.t {@v == '5.4'}?{WHERE a = 1}:{WHERE a = 2}"
        self.assertEqual(" ".join(engineverify.fill(text, {}).split()), "SELECT * FROM t WHERE a = 1")

    def test_statements_split_outside_strings_and_comments(self):
        self.assertEqual(len(engineverify.split_script("SELECT ';' -- ;\n; SELECT 2;", "mysql")), 2)
        self.assertEqual(len(engineverify.split_script("SELECT 1; SELECT 2\nGO\nSELECT 3", "sqlserver")), 2)


@unittest.skipUnless(os.environ.get("FIXWITNESS_ENGINE_URL"), "no SQL Server given")
class RealSqlServer(unittest.TestCase):
    def run_check(self, old, new):
        return engineverify.verify_engine(old, new, "sqlserver", SCHEMA, url=os.environ["FIXWITNESS_ENGINE_URL"])

    def test_difference_found_and_rewrite_passes(self):
        base = "SELECT TOP 100 PERCENT status, COUNT_BIG(*) AS n INTO #t FROM orders {w} GROUP BY status; SELECT * FROM #t"
        rec = self.run_check(base.format(w="WHERE amount > 2"), base.format(w="WHERE amount >= 2"))
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE", rec)
        rec = self.run_check(base.format(w="WHERE amount > 2"), base.format(w="WHERE NOT amount <= 2"))
        self.assertEqual(rec["status"], "PASS", rec)

    def test_a_temporary_table_left_behind_is_compared(self):
        base = "CREATE TABLE #kept (id {kind}); INSERT INTO #kept SELECT order_id FROM orders"
        rec = self.run_check(base.format(kind="int"), base.format(kind="bigint"))
        self.assertNotEqual(rec["verdict"], "equivalent", rec)

    def test_divide_by_zero_on_an_empty_table_is_found(self):
        rec = self.run_check("SELECT 1.0 * COUNT(amount) / COUNT(*) FROM orders",
                             "SELECT CASE WHEN COUNT(*) > 0 THEN 1.0 * COUNT(amount) / COUNT(*) END FROM orders")
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE", rec)


if __name__ == "__main__":
    unittest.main()
