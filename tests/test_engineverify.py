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

    def limit(self):
        pass                                        # a file has no logins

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


class Hints(unittest.TestCase):
    def test_values_that_pass_ranges_and_shifted_columns(self):
        wanted, _ = engineverify.column_hints("SELECT 2003 - a.born AS age FROM c a WHERE a.cust_id BETWEEN 10 AND 20 AND age > 30")
        self.assertIn(1973, wanted["born"])
        self.assertTrue({10, 15, 20} <= set(wanted["cust_id"]))
        wanted, _ = engineverify.column_hints("SELECT id_new + 1000 AS id FROM t WHERE flag = 1")
        self.assertNotIn("id_new", wanted)

    def test_views_in_the_schema_are_followed_to_their_tables(self):
        schema = ["CREATE TABLE c (a int)", "CREATE VIEW v AS SELECT a FROM c", "CREATE VIEW w AS SELECT a FROM v"]
        self.assertEqual(sorted(engineverify.views_used(schema, "SELECT * FROM w")), ["v", "w"])
        self.assertEqual(engineverify.views_used(schema, "SELECT * FROM c"), {})


class Definitions(unittest.TestCase):
    def test_oracle_statements_and_blocks(self):
        script = "CREATE TABLE x (a int);\nBEGIN\n  NULL;\nEND;\n/\nSELECT a / 2, ';' FROM x;\n/\n"
        self.assertEqual(engineverify.split_script(script, "oracle"),
                         ["CREATE TABLE x (a int)", "BEGIN\n  NULL;\nEND;", "SELECT a / 2, ';' FROM x"])

    def test_sqlplus_lines_are_left_out(self):
        script = "rem note\nSET echo ON\nset line 120\ncol attr format a30\nUPDATE t\nSET a = 1;\nPROMPT done"
        self.assertEqual(engineverify.without_sqlplus(script).split(), ["UPDATE", "t", "SET", "a", "=", "1;"])

    def test_definition_changes_are_seen(self):
        self.assertNotEqual(engineverify.definitions_of("CREATE TABLE x (a int DEFAULT 1);"), engineverify.definitions_of("CREATE TABLE x (a int DEFAULT 2);"))
        self.assertNotEqual(engineverify.definitions_of("CREATE TABLE x (a int)"), engineverify.definitions_of("CREATE TABLE x (a int, UNIQUE (a))"))
        self.assertNotEqual(engineverify.definitions_of("CREATE VIEW v AS SELECT a FROM t"), engineverify.definitions_of("CREATE VIEW v AS SELECT b FROM t"))
        self.assertEqual(engineverify.definitions_of("CREATE TABLE x AS SELECT a FROM t"), [])
        self.assertNotEqual(engineverify.definitions_of("COMMENT ON COLUMN x.a IS 'old; one'"),
                            engineverify.definitions_of("COMMENT ON COLUMN x.a IS 'old; two'"))
        self.assertEqual(engineverify.definitions_of("CREATE TABLE x (a int); SELECT 1"), engineverify.definitions_of("CREATE TABLE x (a int); SELECT 2"))

    def test_the_clock_outside_column_defaults(self):
        self.assertFalse(engineverify.reads_clock("CREATE TABLE x (at datetime DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP)"))
        self.assertTrue(engineverify.reads_clock("SELECT a FROM t WHERE d < NOW()"))
        engineverify.check_text("SELECT NOW()", "mysql")
        for text, engine in (("SELECT NOW()", "oracle"), ("SELECT UUID()", "mysql"), ("SELECT SYSDATE()", "mysql")):
            with self.assertRaises(engineverify.Refused):
                engineverify.check_text(text, engine)


@unittest.skipUnless(os.environ.get("FIXWITNESS_ENGINE_URL"), "no SQL Server given")
class RealSqlServer(unittest.TestCase):
    def test_the_current_time_is_fixed_for_both_scripts(self):
        schema = "CREATE TABLE t (id int, d datetime NOT NULL DEFAULT (GETUTCDATE()));"
        script = "SELECT id, GETDATE() AS read_at FROM t WHERE id > {}"
        rec = engineverify.verify_engine("\ufeff" + script.format(1), script.format(2), "sqlserver", schema,
                                         url=os.environ["FIXWITNESS_ENGINE_URL"])
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE", rec["detail"])
        self.assertIn("fixed time", " ".join(rec["notes"]))

    def run_check(self, old, new):
        return engineverify.verify_engine(old, new, "sqlserver", SCHEMA, url=os.environ["FIXWITNESS_ENGINE_URL"])

    def test_difference_found_and_rewrite_passes(self):
        base = "SELECT TOP 100 PERCENT status, COUNT_BIG(*) AS n INTO #t FROM orders {w} GROUP BY status; SELECT * FROM #t"
        rec = self.run_check(base.format(w="WHERE amount > 2"), base.format(w="WHERE amount >= 2"))
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE", rec)
        rec = self.run_check(base.format(w="WHERE amount > 2"), base.format(w="WHERE NOT amount <= 2"))
        self.assertEqual(rec["status"], "PASS", rec)

    def test_rows_respect_keys_and_foreign_keys(self):
        schema = ("CREATE TABLE p (id int PRIMARY KEY);\n"
                  "CREATE TABLE c (id int PRIMARY KEY, p_id int NOT NULL REFERENCES p(id), amount int);")
        query = "SELECT c.id FROM c JOIN p ON p.id = c.p_id WHERE c.amount {} 2"
        rec = engineverify.verify_engine(query.format(">"), query.format(">="), "sqlserver", schema,
                                         url=os.environ["FIXWITNESS_ENGINE_URL"])
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE", rec)

    def test_a_view_from_one_run_does_not_break_the_next(self):
        script = "CREATE VIEW v AS SELECT a FROM t WHERE a > {}"
        rec = engineverify.verify_engine(script.format(1), script.format(1) + " AND a IS NOT NULL", "sqlserver",
                                         "CREATE TABLE t (a int)", url=os.environ["FIXWITNESS_ENGINE_URL"])
        self.assertNotIn("new script fails", rec["detail"])
        self.assertNotEqual(rec["status"], "FAIL_DIVERGENCE", rec)

    def test_a_temporary_table_left_behind_is_compared(self):
        base = "CREATE TABLE #kept (id {kind}); INSERT INTO #kept SELECT order_id FROM orders"
        rec = self.run_check(base.format(kind="int"), base.format(kind="bigint"))
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE", rec)
        self.assertIn("column types changed", rec["detail"])
        result = "SELECT CAST(NULL AS {}) AS x FROM orders"
        rec = self.run_check(result.format("int"), result.format("decimal(10,2)"))
        self.assertIn("number -> decimal", rec["detail"], rec)

    def test_divide_by_zero_on_an_empty_table_is_found(self):
        rec = self.run_check("SELECT 1.0 * COUNT(amount) / COUNT(*) FROM orders",
                             "SELECT CASE WHEN COUNT(*) > 0 THEN 1.0 * COUNT(amount) / COUNT(*) END FROM orders")
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE", rec)

    def test_a_write_to_another_database_is_refused_by_the_server(self):
        url = os.environ["FIXWITNESS_ENGINE_URL"]
        u = serverdb.urlparse(url)
        admin = serverdb.SqlServer(u.hostname, u.port or 1433, u.username or "sa", u.password).connect()
        cur = admin.cursor()
        cur.execute("CREATE DATABASE fw_keep")
        try:
            cur.execute("CREATE TABLE fw_keep.dbo.k (a int); INSERT INTO fw_keep.dbo.k VALUES (7)")
            rec = engineverify.verify_engine("INSERT INTO fw_keep.dbo.k SELECT a FROM t",
                                             "INSERT INTO fw_keep.dbo.k SELECT a FROM t WHERE a > 0", "sqlserver",
                                             "CREATE TABLE t (a int)", url=url, max_inputs=6)
            self.assertEqual(rec["status"], "UNSURE", rec["detail"])
            self.assertIn("outside the test database", rec["detail"])
            cur.execute("SELECT count(*) FROM fw_keep.dbo.k")
            self.assertEqual(cur.fetchone()[0], 1)
        finally:
            cur.execute("DROP DATABASE fw_keep")
            admin.close()


if __name__ == "__main__":
    unittest.main()


class MySqlText(unittest.TestCase):
    def test_a_change_inside_an_executable_comment_is_not_dropped(self):
        old = engineverify.mysql_text("SELECT 1;\n/*!40000 UPDATE t SET a=2 */;")
        new = engineverify.mysql_text("SELECT 1;\n/*!40000 UPDATE t SET a=3 */;")
        self.assertNotEqual(engineverify.plain(old), engineverify.plain(new))
        self.assertEqual(engineverify.split_script(old, "mysql"), ["SELECT 1", "UPDATE t SET a=2"])

    def test_hash_comments_and_escaped_quotes(self):
        text = engineverify.mysql_text("# it's a note; here\nSELECT 'it\\'s; #x', \"a'b\" FROM t; -- done")
        self.assertEqual(engineverify.split_script(text, "mysql"), ["SELECT 'it''s; #x', 'a''b' FROM t"])

    def test_quotes_inside_a_double_quoted_string(self):
        self.assertEqual(engineverify.mysql_text('SELECT "a = \'\'", "say ""x""", \'it\'\'s ""\';'),
                         "SELECT 'a = ''''', 'say \"x\"', 'it''s \"\"';")

    def test_delimiter_lines_set_where_statements_end(self):
        text = "DELIMITER //\nCREATE PROCEDURE f() BEGIN SELECT ';'; END //\nDELIMITER ;\nCALL f();"
        self.assertEqual(engineverify.split_script(engineverify.mysql_text(text), "mysql"),
                         ["CREATE PROCEDURE f() BEGIN SELECT ';'; END", "CALL f()"])

    def test_a_declared_table_is_never_replaced_by_a_guess(self):
        class Runner:
            tables: dict = {}

            def run(self, pieces, data):
                return "err", "(1146, \"Table 'db.p' doesn't exist\")"

            def define(self, name, columns):
                raise AssertionError("guessed " + name)

        self.assertEqual(engineverify.learn_tables(Runner(), ["SELECT * FROM p"], ["SELECT * FROM p"], {"p"}), {})


class OutsideTheTestDatabase(unittest.TestCase):
    def test_a_script_that_switches_database_is_refused(self):
        for engine, text in (("mysql", "USE prod;\nDELETE FROM t;"), ("sqlserver", "use [prod]\nGO\nDELETE FROM t"),
                             ("mysql", "DROP SCHEMA prod;")):
            with self.assertRaises(engineverify.Refused):
                engineverify.check_text(text, engine)
        engineverify.check_text("SELECT a FROM t\nUSE INDEX (i);", "mysql")

    def test_schema_statements_that_leave_the_test_database_are_not_sent(self):
        sent = []

        class Cursor:
            def execute(self, sql, *args):
                sent.append(sql)

        class Engine:
            name = "mysql"

            def connect(self):
                return mock.Mock(cursor=lambda: Cursor())

        text = "CREATE DATABASE zm; USE zm; DROP DATABASE old; CREATE TABLE t (backup int); CREATE USER x;"
        engineverify.Runner(Engine(), False).create(engineverify.split_script(text, "mysql"), set())
        self.assertEqual(sent, ["SET foreign_key_checks = 0", "CREATE TABLE t (backup int)"])
