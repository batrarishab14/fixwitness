"""`verify --engine mysql` against a real server: set FIXWITNESS_MYSQL_URL to run these."""
import os
import unittest

from fixwitness import engineverify


@unittest.skipUnless(os.environ.get("FIXWITNESS_MYSQL_URL"), "needs a MySQL server")
class RealMySql(unittest.TestCase):
    def test_what_the_schema_already_holds_and_old_defaults_do_not_stop_a_run(self):
        schema = ("--Orders\nCREATE TABLE orders (order_id int not null, amount int, "
                  "due datetime not null default '0000-00-00 00:00:00');")
        script = "DROP INDEX gone ON orders; SELECT order_id FROM orders WHERE amount > {}"
        rec = engineverify.verify_engine(script.format(1), script.format(2), "mysql", schema,
                                         url=os.environ["FIXWITNESS_MYSQL_URL"])
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE", rec)
        notes = " ".join(rec["notes"])
        self.assertIn("left out", notes)
        self.assertIn("no space", notes)

    def check(self, old, new, schema):
        return engineverify.verify_engine(old, new, "mysql", schema, url=os.environ["FIXWITNESS_MYSQL_URL"],
                                          max_inputs=10)

    def test_a_table_with_a_comment_after_code_and_no_space_is_created(self):
        schema = "create table t (a int  --the amount\n, due datetime not null default '0000-00-00 00:00:00'\n);"
        rec = self.check("SELECT a FROM t WHERE a > 1;", "SELECT a FROM t WHERE a > 2;", schema)
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE", rec["detail"])
        self.assertIn("no space", " ".join(rec["notes"]))

    def test_a_table_with_new_ids_and_a_zero_date_default_can_be_filled(self):
        schema = "create table t (id int auto_increment primary key, a int, due datetime not null default 0);"
        script = "CREATE INDEX t_a ON t (a); SELECT a FROM t WHERE a > {};"
        rec = self.check(script.format(1), script.format(2), schema)
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE", rec["detail"])
        self.assertIn("strict mode", " ".join(rec["notes"]))

    def test_a_primary_or_foreign_key_that_is_already_there_is_left_out(self):
        schema = ("create table p (id int primary key); create table c (p int, constraint fk_c foreign key (p) "
                  "references p (id));")
        script = ("ALTER TABLE p ADD PRIMARY KEY (id); ALTER TABLE c ADD CONSTRAINT fk_c FOREIGN KEY (p) "
                  "REFERENCES p (id); SELECT p FROM c WHERE p > {};")
        rec = self.check(script.format(1), script.format(2), schema)
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE", rec["detail"])
        self.assertIn("left out", " ".join(rec["notes"]))

    def test_tables_too_wide_for_utf8mb4_are_built_in_latin1(self):
        columns = ", ".join(f"c{i} varchar(4000)" for i in range(6))
        schema = f"create table p (id int primary key); create view v as select id from p; " \
                 f"create table w (id int, a int, {columns}, foreign key (id) references p (id));"
        rec = self.check("SELECT a FROM w WHERE a > 1;", "SELECT a FROM w WHERE a > 2;", schema)
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE", rec["detail"])
        self.assertIn("latin1", " ".join(rec["notes"]))

    def test_tables_that_point_at_each_other_can_be_emptied(self):
        schema = ("create table u (id int primary key, by_id int, foreign key (by_id) references u (id)); "
                  "create table g (id int primary key, u_id int, foreign key (u_id) references u (id));")
        rec = self.check("SELECT id FROM u WHERE id > 1;", "SELECT id FROM u WHERE id > 2;", schema)
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE", rec["detail"])

    def test_new_ids_are_the_same_on_every_run(self):
        schema = "create table s (a int); create table t (id int auto_increment primary key, a int);"
        rec = self.check("INSERT INTO t (a) SELECT a FROM s;", "INSERT INTO t (a) SELECT a FROM s WHERE 1 = 1;", schema)
        self.assertEqual(rec["status"], "PASS", rec["detail"])

    def test_a_schema_file_that_selects_its_own_database(self):
        schema = "CREATE DATABASE app; USE app; create table c (p int, foreign key (p) references p (id)); " \
                 "create table p (id int primary key, n tinytext default '');"
        rec = self.check("SELECT p FROM c;", "SELECT p FROM c WHERE p > 0;", schema)
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE", rec["detail"])
        self.assertNotIn("notes", rec)

    def test_two_statements_before_a_custom_delimiter_both_run(self):
        head = "DELIMITER //\nDROP TABLE IF EXISTS x; CREATE TABLE x AS SELECT a FROM s"
        rec = self.check(head + " //", head + " WHERE a > 0 //", "create table s (a int);")
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE", rec["detail"])

    def test_a_table_named_only_in_a_prepared_string_is_filled(self):
        head = 'SET @q = "UPDATE t SET a = 0 WHERE a > {}"; PREPARE s FROM @q; EXECUTE s;'
        rec = self.check(head.format(1), head.format(2), "create table t (a int);")
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE", rec["detail"])
