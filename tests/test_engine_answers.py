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


class UpgradeScripts(unittest.TestCase):
    SCHEMA_AFTER = "CREATE TABLE orders (order_id int not null, amount int, note varchar(10));"
    SCRIPT = "ALTER TABLE orders ADD COLUMN note varchar(10); UPDATE orders SET note = 'x' WHERE amount > {};"

    def test_columns_both_scripts_add_are_left_to_the_scripts(self):
        rec = check(self.SCRIPT.format(2), self.SCRIPT.format(3), self.SCHEMA_AFTER)
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE", rec)
        self.assertIn("orders.note", rec["notes"][0])

    def test_what_is_added_is_read_from_both_forms(self):
        text = ("ALTER TABLE `a` ADD b int, ADD COLUMN c int, ADD UNIQUE KEY d (b), ADD CONSTRAINT e CHECK (b > 0);"
                "CREATE INDEX f ON a (c); ALTER TABLE a ADD PRIMARY KEY (b); ALTER TABLE a ADD UNIQUE g (b), ADD keyword int")
        self.assertEqual(engineverify._added(text), {("column", "a", "b"), ("column", "a", "c"),
                                                     ("index", "a", "d"), ("index", "a", "f"),
                                                     ("index", "a", "g"), ("column", "a", "keyword")})

    def test_a_column_only_one_script_adds_stays_in_the_schema(self):
        plain = "UPDATE orders SET amount = 1;"
        statements, _ = engineverify.added_by_both(self.SCRIPT.format(2), plain, self.SCHEMA_AFTER, FileEngine("h", 1, "u", "p"))
        self.assertEqual(statements, [])

    def test_spacing_in_a_definition_is_no_change(self):
        self.assertEqual(engineverify._unspaced(["primary key(a, b)"]), engineverify._unspaced(["primary key (a,b)"]))
        self.assertNotEqual(engineverify._unspaced(["default 'a ('"]), engineverify._unspaced(["default 'a('"]))


class Loaders(unittest.TestCase):
    def test_a_dash_line_with_no_space_is_read_as_a_comment_outside_strings(self):
        text = "--Dictionary\nSELECT '\n--kept', 5\n--1;\n  --noqa:disable=LT09\nSELECT 1; -- note"
        cleaned, found = engineverify.bare_comments(text)
        self.assertEqual(found, 2)
        for kept in ("'\n--kept'", "--1;", "-- note"):
            self.assertIn(kept, cleaned)

    def test_the_sql_server_clock_is_fixed_outside_strings(self):
        text = "SELECT GETDATE(), getutcdate (), CURRENT_TIMESTAMP, 'getdate()', t.current_timestamp FROM t -- getdate()"
        fixed, found = engineverify.fixed_clock(text)
        self.assertEqual(found, 3)
        self.assertIn("'getdate()'", fixed)
        self.assertIn("-- getdate()", fixed)
        self.assertNotEqual(engineverify.fixed_clock("GETDATE()")[0], engineverify.fixed_clock("GETUTCDATE()")[0])

    def test_the_oracle_clock_is_fixed_outside_strings(self):
        text = "SELECT SYSDATE, systimestamp, 'sysdate', t.sysdate, my_sysdate FROM dual -- sysdate"
        fixed, found = engineverify.fixed_clock(text, "oracle")
        self.assertEqual(found, 2)
        for kept in ("'sysdate'", "t.sysdate", "my_sysdate", "-- sysdate"):
            self.assertIn(kept, fixed)

    def test_named_arguments_and_declared_names_are_not_asked_for(self):
        text = "EXEC sys.sp_executesql @statement = N'x'; CREATE PROCEDURE p @id uniqueidentifier AS SELECT @id + @other"
        self.assertEqual(engineverify.missing_parameters(text, "sqlserver"), ["@other"])

    def test_a_table_altered_before_the_script_creates_it_was_there_already(self):
        script = "ALTER TABLE app.t ADD b int; CREATE TABLE app.t (a int); CREATE TABLE u (a int); ALTER TABLE u ADD b int;"
        self.assertEqual(engineverify._creates_anew(script), {"u"})

    def test_a_comment_after_code_with_no_space_is_removed_outside_strings_only(self):
        text = "name varchar(20)\t  --name used\n, b int DEFAULT ' --x', c int --1\n"
        cut, found = engineverify.bare_comments(text, engineverify._STRING_OR_TRAILING)
        self.assertEqual(found, 1)
        self.assertNotIn("--name", cut)
        self.assertIn("' --x'", cut)
        self.assertIn("--1", cut)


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
