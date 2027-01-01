"""`verify --engine`: answers for column types, templated scripts, dropped objects and case-insensitive values."""
import unittest
from unittest import mock

from test_engineverify import FileEngine, check

from fixwitness import engineverify, serverdb


class ColumnTypes(unittest.TestCase):
    def test_a_changed_data_type_is_a_difference(self):
        rec = check("CREATE TABLE out1 AS SELECT order_id, CAST(NULL AS int) AS a FROM orders",
                    "CREATE TABLE out1 AS SELECT order_id, CAST(NULL AS real) AS a FROM orders")
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE", rec)
        self.assertIn("column types changed", rec["detail"])
        self.assertTrue(rec["counterexample"]["old_result"] != rec["counterexample"]["new_result"], rec)

    def test_only_a_change_of_data_type_counts_as_one(self):
        differ = engineverify._data_types_differ
        self.assertTrue(differ("table t.a int -> varchar(255)"))
        self.assertTrue(differ("table t.a varchar(50) not null -> varchar(255) not null"))
        self.assertFalse(differ("table t.a int not null -> int"))
        self.assertFalse(differ("table t.a int -> int not null"))
        self.assertTrue(differ("table t.a bigint -> int not null"))


class Templates(unittest.TestCase):
    SCRIPT = ('SELECT order_id, {@v == "2.7"} ? { amount } {@v == "3.0"} ? { status } FROM orders')

    def test_a_value_no_branch_asks_for_is_named(self):
        rec = check(self.SCRIPT, self.SCRIPT + " WHERE 1=1", variables={"v": "3.3"})
        self.assertIn("v=3.3 is none of the values the script tests for (2.7, 3.0)", rec["detail"], rec)
        self.assertEqual(engineverify.unmatched_values(self.SCRIPT, {"v": "3.0"}), [])
        self.assertEqual(engineverify.unmatched_values('{@debug == "true"} ? {x}', {"debug": "false"}), [])

    def test_a_table_name_is_offered_and_not_applied(self):
        old = "IF OBJECT_ID('tempdb..@table_name', 'U') IS NOT NULL DROP TABLE @table_name; CREATE TABLE @table_name (a int)"
        new = "DROP TABLE IF EXISTS @table_name; CREATE TABLE @table_name (a int)"
        rec = check(old, new)
        self.assertEqual(rec["status"], "NEEDS_INPUT", rec)
        self.assertEqual(rec["suggested_vars"], {"table_name": "#fw_table_name"})
        self.assertIn("--var table_name=#fw_table_name", rec["detail"])

    def test_a_parameter_used_as_a_value_gets_no_offer(self):
        self.assertEqual(engineverify.table_name_values(["@limit"], "SELECT * FROM orders WHERE amount > @limit"), {})
        self.assertEqual(engineverify.table_name_values(["@t"], "SELECT * FROM @schema.@t"), {"t": "fw_t"})

    def test_the_server_errors_for_unreadable_text_are_recognised(self):
        for text in ("(156, \"Incorrect syntax near the keyword 'database'.", "(205, 'All queries combined",
                     "(120, 'The select list for the INSERT", "ORA-00933: SQL command not properly ended"):
            self.assertTrue(engineverify._SYNTAX.search(text), text)
        self.assertFalse(engineverify._SYNTAX.search("(208, \"Invalid object name 'x'.\")"))


class Drops(unittest.TestCase):
    def test_a_drop_running_cannot_see_is_no_verdict(self):
        keep = "SELECT order_id FROM orders WHERE amount > 2;"
        rec = check(keep + " DROP TABLE IF EXISTS archive;", keep)
        self.assertEqual(rec["status"], "UNSURE", rec)
        self.assertIn("table archive", rec["detail"])

    def test_the_same_drops_written_differently_still_pass(self):
        keep = "SELECT order_id FROM orders WHERE amount > 2;"
        rec = check(keep + " DROP TABLE IF EXISTS a; DROP TABLE IF EXISTS b;", keep + " DROP TABLE IF EXISTS b; DROP TABLE IF EXISTS a;")
        self.assertEqual(rec["status"], "PASS", rec)


class CaseInsensitive(FileEngine):
    name = "sqlserver"                               # the rules for a case-insensitive collation apply


def insensitive(old, new):
    with mock.patch.dict(serverdb.ENGINES, {"sqlserver": CaseInsensitive}):
        return engineverify.verify_engine(old, new, "sqlserver", "CREATE TABLE t (name varchar(5) COLLATE NOCASE);",
                                          url="x://h")


class LetterCase(unittest.TestCase):
    GROUPED = "SELECT name, count(*) AS n FROM t GROUP BY name"
    BACKWARDS = "SELECT name, count(*) AS n FROM (SELECT name FROM t ORDER BY rowid DESC) GROUP BY name"

    def test_a_spelling_picked_by_chance_is_not_a_difference(self):
        rec = insensitive(self.GROUPED, self.BACKWARDS)
        self.assertEqual(rec["status"], "PASS", rec)
        self.assertIn("left out", rec["detail"])

    def test_a_real_change_of_case_is_not_the_same(self):
        for new in ("SELECT lower(name), count(*) FROM t GROUP BY name",
                    "SELECT name, count(*) FROM t GROUP BY name COLLATE BINARY"):
            self.assertNotEqual(insensitive(self.GROUPED, new)["status"], "PASS", new)


class TsqlRoute(unittest.TestCase):
    def test_tsql_goes_to_a_server_only_when_one_is_given(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            self.assertIsNone(serverdb.engine_for("tsql", None))
            self.assertIsNone(serverdb.engine_for("snowflake", "sqlserver://sa@h"))
            self.assertIsNone(serverdb.engine_for("tsql", "mysql://root@h"))
            self.assertEqual(serverdb.engine_for("TSQL", "sqlserver://sa@h"), ("sqlserver", "sqlserver://sa@h"))
        with mock.patch.dict("os.environ", {"FIXWITNESS_ENGINE_URL": "mssql://sa@h"}):
            self.assertEqual(serverdb.engine_for("mssql"), ("sqlserver", "mssql://sa@h"))


if __name__ == "__main__":
    unittest.main()
