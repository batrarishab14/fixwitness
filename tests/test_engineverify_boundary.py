"""A check against a server given by URL cannot change anything outside its test database. Each class runs when its
server is named: FIXWITNESS_ENGINE_URL (SQL Server), FIXWITNESS_MYSQL_URL, FIXWITNESS_ORACLE_URL,
FIXWITNESS_POSTGRES_URL."""
import os
import unittest

from fixwitness import engineverify, pgrun, serverdb


class NoLimit(unittest.TestCase):
    def test_db2_takes_no_url(self):
        with self.assertRaises(serverdb.Unavailable):
            serverdb.Db2("h", 1, "u", "p").make_login(None, "p")


class Outside:
    """`outside()` makes a table elsewhere on the server; the check must leave it alone."""

    name = url = ""
    setup: tuple = ()
    count = target = ""
    drop: tuple = ()

    def admin(self, sql):
        engine = serverdb.ENGINES[self.name]
        u = serverdb.urlparse(self.url)
        con = engine(u.hostname, u.port or engine.port, u.username or engine.user_name, u.password).connect()
        cur = con.cursor()
        cur.execute(sql)
        rows = cur.fetchall() if cur.description else []
        con.close()
        return rows

    def test_a_write_to_another_database_is_refused_by_the_server(self):
        for sql in self.setup:
            self.admin(sql)
        try:
            old = f"INSERT INTO {self.target} SELECT a FROM t;"
            new = f"INSERT INTO {self.target} SELECT a FROM t WHERE a > 0;"
            rec = engineverify.verify_engine(old, new, self.name, "CREATE TABLE t (a int);", url=self.url,
                                             max_inputs=6)
            self.assertIn(rec["status"], ("UNSURE", "NEEDS_SCHEMA"), rec["detail"])   # Oracle hides the table
            self.assertEqual(self.admin(self.count)[0][0], 1)
        finally:
            for sql in self.drop:
                self.admin(sql)


@unittest.skipUnless(os.environ.get("FIXWITNESS_MYSQL_URL"), "needs a MySQL server")
class MySqlOutside(Outside, unittest.TestCase):
    name, url = "mysql", os.environ.get("FIXWITNESS_MYSQL_URL", "")
    setup = ("CREATE DATABASE fw_keep", "CREATE TABLE fw_keep.k (a int)", "INSERT INTO fw_keep.k VALUES (7)")
    target, count, drop = "fw_keep.k", "SELECT count(*) FROM fw_keep.k", ("DROP DATABASE fw_keep",)


@unittest.skipUnless(os.environ.get("FIXWITNESS_ORACLE_URL"), "needs an Oracle server")
class OracleOutside(Outside, unittest.TestCase):
    name, url = "oracle", os.environ.get("FIXWITNESS_ORACLE_URL", "")
    setup = ("CREATE TABLE system.fw_keep (a int)", "INSERT INTO system.fw_keep VALUES (7)")
    target, count, drop = "system.fw_keep", "SELECT count(*) FROM system.fw_keep", ("DROP TABLE system.fw_keep",)


@unittest.skipUnless(os.environ.get("FIXWITNESS_POSTGRES_URL"), "needs a Postgres server")
class PostgresOutside(unittest.TestCase):
    def test_project_sql_cannot_write_or_commit(self):
        with pgrun.engine(os.environ["FIXWITNESS_POSTGRES_URL"]):
            for sql in ("SELECT 1; COMMIT; CREATE TABLE fw_left (a int)", "CREATE TABLE fw_left (a int)"):
                with self.assertRaises(Exception):
                    pgrun.execute(sql, {"t": {"a": "int"}}, {"t": [(1,)]})
            self.assertEqual(pgrun.execute("SELECT a FROM t", {"t": {"a": "int"}}, {"t": [(1,)]}).rows, [("1",)])
            self.assertEqual(pgrun.execute("SELECT to_regclass('fw_left')::text AS r", {}, {}).rows, [(None,)])
