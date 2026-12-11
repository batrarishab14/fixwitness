"""`fixwitness verify old.sql new.sql`: schema inferred from the SQL, UNVERIFIED (never a pass) when it cannot be."""
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "benchmark" / "standalone_spec"
sys.path.insert(0, str(ROOT / "src"))

HAVE = all(importlib.util.find_spec(m) for m in ("duckdb", "sqlglot"))


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class VerifySql(unittest.TestCase):
    def test_spec_sql_cases_without_a_schema_file(self):
        from fixwitness.standalone import verify_sql
        m = json.loads((SPEC / "manifest.json").read_text())
        for c in m["cases"]:
            if c["stack"] != "sql":
                continue
            with self.subTest(case=c["id"]):
                rec = verify_sql((SPEC / c["old"]).read_text(), (SPEC / c["new"]).read_text(), None)
                self.assertEqual(rec["schema_source"], "inferred")
                self.assertEqual(rec["verdict"], c["expected"])

    def test_status_labels_and_repro_runs_in_plain_duckdb(self):
        import duckdb
        from fixwitness.standalone import verify_sql
        m = json.loads((SPEC / "manifest.json").read_text())
        for c in m["cases"]:
            if c["stack"] != "sql" or c["role"] == "finops":
                continue
            with self.subTest(case=c["id"]):
                rec = verify_sql((SPEC / c["old"]).read_text(), (SPEC / c["new"]).read_text(), None)
                self.assertEqual(rec["status"], "FAIL_DIVERGENCE" if c["expected"] == "different" else "PASS")
                self.assertEqual(rec["verdict"], c["expected"])   # existing verdict names unchanged
                if rec["status"] == "FAIL_DIVERGENCE":
                    con = duckdb.connect()
                    con.execute(rec["repro_sql"])     # runs cleanly with no fixwitness code
                    only_old = con.execute("SELECT * FROM old_query EXCEPT ALL SELECT * FROM new_query").fetchall()
                    only_new = con.execute("SELECT * FROM new_query EXCEPT ALL SELECT * FROM old_query").fetchall()
                    self.assertTrue(only_old or only_new, "the reproducer must show the difference")
                else:
                    self.assertNotIn("repro_sql", rec)

    def test_needs_schema_and_unsure_are_not_passes(self):
        from fixwitness.standalone import verify_sql
        self.assertEqual(verify_sql("select * from t", "select * from t")["status"], "NEEDS_SCHEMA")
        self.assertEqual(verify_sql("select a.id, name from a join b on a.id = b.id", "select 1 from a")["status"], "NEEDS_SCHEMA")
        # a query the engine cannot run on the inferred schema is UNSURE, never PASS
        rec = verify_sql("select id from t where id = 1", "select nosuchfn(id) from t where id = 1")
        self.assertEqual(rec["status"], "UNSURE")

    def test_dialect_gate_gives_unsure_not_a_verdict(self):
        from fixwitness.standalone import verify_sql
        cases = {
            "qualify": ("select id from t qualify row_number() over (partition by id order by x) = 1",) * 2,
            "int division": ("select a / b as r from t", "select b / a as r from t"),
            "json": ("select json_extract(x, '$.a') from t",) * 2,
            "limit without nulls clause": ("select id from t order by x limit 1", "select id from t order by x desc limit 1"),
        }
        for name, (o, n) in cases.items():
            with self.subTest(case=name):
                rec = verify_sql(o, n, "create table t (id integer, x integer, a integer, b integer);")
                self.assertEqual(rec["status"], "UNSURE", rec.get("detail"))
        # an unmeasured dialect is UNSURE too, a plain DuckDB query is not
        self.assertEqual(verify_sql("select id from t", "select id from t", "create table t (id integer);", "tsql")["status"], "UNSURE")
        self.assertEqual(verify_sql("select id from t", "select id from t", "create table t (id integer);")["status"], "PASS")

    def test_bigquery_round_trip_clean_runs_unclean_is_unsure(self):
        """Owner rule (a): BigQuery/Snowflake run on DuckDB only when sqlglot maps everything and no known difference is found."""
        from fixwitness.standalone import verify_sql
        ddl = "create table t (id integer, x integer);"
        rec = verify_sql("select id from t where x > 1", "select id from t where x >= 1", ddl, "bigquery")
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE", rec.get("detail"))
        rec = verify_sql("select id from t where x > 1", "select id from t where 1 < x", ddl, "bigquery")
        self.assertEqual(rec["status"], "PASS", rec.get("detail"))
        self.assertTrue(any("not run on bigquery" in n for n in rec["notes"]), rec["notes"])
        # a known difference still blocks (integer division), as does an unmapped function
        rec = verify_sql("select id / x from t", "select id / x from t", ddl, "bigquery")
        self.assertEqual(rec["status"], "UNSURE")
        rec = verify_sql("select id from t", "select id from t", ddl, "mysql")
        self.assertEqual(rec["status"], "UNSURE")

    def test_select_star_only_is_unverified(self):
        from fixwitness.standalone import verify_sql
        rec = verify_sql("select * from t", "select * from t")
        self.assertEqual(rec["verdict"], "unverified")
        self.assertIn("nothing was run", rec["detail"])

    def test_ambiguous_unqualified_column_is_unverified(self):
        from fixwitness.standalone import verify_sql
        q = "select a.id, name from a join b on a.id = b.id"
        rec = verify_sql(q, q)
        self.assertEqual(rec["verdict"], "unverified")

    def test_unreadable_sql_is_unverified(self):
        from fixwitness.standalone import verify_sql
        self.assertEqual(verify_sql("select from where", "select 1 from t")["verdict"], "unverified")

    def test_given_schema_overrides_inference(self):
        from fixwitness.standalone import verify_sql
        rec = verify_sql("select x from t", "select x + 0 from t", "create table t (x integer);")
        self.assertEqual(rec["schema_source"], "given")

    def test_cli_exit_codes(self):
        def run(old, new):
            with tempfile.TemporaryDirectory() as d:
                (Path(d) / "o.sql").write_text(old)
                (Path(d) / "n.sql").write_text(new)
                return subprocess.run([sys.executable, "-m", "fixwitness", "verify", str(Path(d) / "o.sql"), str(Path(d) / "n.sql")],
                                      capture_output=True, text=True, env={"PYTHONPATH": str(ROOT / "src"), "PATH": "/usr/bin:/bin"}).returncode
        self.assertEqual(run("select id from o where amount >= 5", "select id from o where amount > 5"), 1)
        self.assertEqual(run("select id from o where status in ('a','b')", "select id from o where status = 'a' or status = 'b'"), 0)
        self.assertEqual(run("select * from t", "select * from t"), 2)


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class VerifyNoTableFiles(unittest.TestCase):
    """Files that read no table: scalar function definitions, DDL/scripts, table-less SELECTs."""

    F = "CREATE FUNCTION f(x INT64, s STRING) RETURNS INT64 AS (CASE WHEN s IS NULL THEN x ELSE x + 1 END);"

    def v(self, old, new, dialect="duckdb"):
        from fixwitness.standalone import verify_sql
        return verify_sql(old, new, None, dialect)

    # --- scalar functions
    def test_function_equivalent_and_different(self):
        rec = self.v(self.F, self.F.replace("x + 1", "1 + x"))
        self.assertEqual((rec["status"], rec["schema_source"]), ("PASS", "declared"))
        rec = self.v(self.F, self.F.replace("x + 1", "x + 2"))
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE")
        self.assertIn("fw_udf_args", rec["schema"])
        self.assertEqual(rec["schema"]["fw_udf_args"], {"x": "integer", "s": "text"})   # the DECLARED kinds

    def test_parameter_kinds_are_the_declared_ones_not_guessed_from_names(self):
        # `id_count` would be guessed an integer and `d` text by name/use; the declaration says STRING and DATE
        rec = self.v("CREATE FUNCTION f(id_count STRING, d DATE) AS (CONCAT(id_count, CAST(d AS STRING)))",
                     "CREATE FUNCTION f(id_count STRING, d DATE) AS (CONCAT(id_count, CAST(d AS STRING), ''))")
        self.assertEqual(rec["schema"]["fw_udf_args"], {"id_count": "text", "d": "date"})

    def test_unused_parameter_still_in_the_declared_table(self):
        rec = self.v("CREATE FUNCTION f(a INT64, b STRING) AS (a)", "CREATE FUNCTION f(a INT64, b STRING) AS (a + 1)")
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE")
        self.assertEqual(set(rec["schema"]["fw_udf_args"]), {"a", "b"})

    def test_function_without_parameters_is_run(self):
        self.assertEqual(self.v("CREATE FUNCTION f() AS (1)", "CREATE FUNCTION f() AS (2)")["status"], "FAIL_DIVERGENCE")
        self.assertEqual(self.v("CREATE FUNCTION f() AS (1 + 1)", "CREATE FUNCTION f() AS (2)")["status"], "PASS")

    def test_scalar_subquery_body(self):
        rec = self.v("CREATE FUNCTION f(a INT64) AS ((SELECT a + 1))", "CREATE FUNCTION f(a INT64) AS ((SELECT a + 2))")
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE")

    def test_changed_signature_is_unsure_never_a_verdict(self):
        for new in (self.F.replace("x INT64", "x NUMERIC"), self.F.replace("f(", "g("), self.F.replace("RETURNS INT64", "RETURNS STRING"),
                    self.F.replace("s STRING", "t STRING").replace("s IS", "t IS"), self.F.replace("(x INT64, s STRING)", "(s STRING, x INT64)"),
                    self.F.replace("x INT64, ", "")):
            with self.subTest(new=new):
                rec = self.v(self.F, new, "bigquery")
                self.assertEqual(rec["status"], "UNSURE")
                self.assertIn("signature changed", rec["detail"])
                self.assertEqual(rec["verdict"], "unverified")

    def test_unsupported_declared_types_are_refused_not_guessed(self):
        for ty in ("ARRAY<INT64>", "STRUCT<a INT64>", "BYTES", "ANY TYPE", "JSON"):
            with self.subTest(ty=ty):
                f = f"CREATE FUNCTION f(a {ty}) AS (1)"
                rec = self.v(f, f.replace("(1)", "(2)"), "bigquery")
                self.assertIn(rec["status"], ("UNSURE", "NEEDS_SCHEMA"))
                self.assertNotIn(rec["verdict"], ("equivalent", "different"))

    def test_body_reading_an_undeclared_name_is_refused(self):
        rec = self.v("CREATE FUNCTION f(a INT64) AS (a + z)", "CREATE FUNCTION f(a INT64) AS (a + z + 1)")
        self.assertEqual(rec["status"], "NEEDS_SCHEMA")
        self.assertIn("not a declared parameter", rec["detail"])

    def test_non_scalar_or_non_sql_functions_are_refused(self):
        js = "CREATE FUNCTION f(a INT64) RETURNS INT64 LANGUAGE js AS 'return %d;'"
        rec = self.v(js % 1, js % 2, "bigquery")
        self.assertEqual((rec["status"], rec["verdict"]), ("UNSURE", "unverified"))
        tf = "CREATE TABLE FUNCTION f(a INT64) AS (SELECT a + %d AS b)"
        rec = self.v(tf % 1, tf % 2, "bigquery")      # a table function cannot be told from a scalar one by its body: refused
        self.assertEqual((rec["status"], rec["verdict"]), ("UNSURE", "unverified"))

    def test_function_vs_query_is_refused(self):
        rec = self.v("CREATE FUNCTION f() AS (1)", "SELECT 1")
        self.assertEqual(rec["verdict"], "unverified")
        self.assertIn("cannot be compared with each other", rec["detail"])

    # --- test SELECTs that follow a function
    def test_trailing_table_less_test_calls_are_not_the_body_and_are_reported(self):
        old = self.F + "\nSELECT assert.equals(2, f(1, 'a'));"
        new = self.F.replace("x + 1", "1 + x") + "\nSELECT assert.equals(2, f(1, 'a')), assert.equals(1, f(1, NULL));"
        rec = self.v(old, new)
        self.assertEqual(rec["status"], "PASS")
        self.assertTrue(any("1 old / 1 new test statement(s)" in n and "neither run nor compared" in n for n in rec["notes"]))
        self.assertNotIn("assert", rec["old"]["sql"])      # the test call is not part of what was compared

    def test_a_trailing_select_that_reads_a_table_is_not_taken_for_a_test(self):
        rec = self.v(self.F + "\nSELECT f(a, b) FROM t", self.F.replace("x + 1", "x + 2") + "\nSELECT f(a, b) FROM t")
        self.assertEqual(rec["verdict"], "unverified")
        self.assertNotIn(rec["status"], ("PASS", "FAIL_DIVERGENCE"))

    def test_a_trailing_select_that_does_not_call_the_function_is_refused(self):
        rec = self.v(self.F + "\nSELECT 5", self.F + "\nSELECT 6")
        self.assertEqual(rec["verdict"], "unverified")

    def test_temp_function_plus_real_query_stays_a_query(self):
        # CREATE TEMP FUNCTION is a helper of the query below it: the SELECT is the thing compared, it is never dropped
        old = "CREATE TEMP FUNCTION f(x INT64) AS (x + 1);\nSELECT f(a) AS r FROM t"
        new = "CREATE TEMP FUNCTION f(x INT64) AS (x + 1);\nSELECT f(a) + 1 AS r FROM t"
        rec = self.v(old, new, "bigquery")
        self.assertNotIn("fw_udf_args", rec.get("schema", {}))
        self.assertNotIn("test statement", " ".join(rec.get("notes", [])))

    def test_two_functions_or_function_plus_ddl_are_refused(self):
        rec = self.v(self.F + "\n" + self.F.replace("f(", "g("), self.F)
        self.assertEqual(rec["verdict"], "unverified")
        rec = self.v(self.F + "\nCREATE TABLE t (a INT)", self.F)
        self.assertEqual(rec["verdict"], "unverified")

    def test_bigquery_function_reaches_the_dialect_gate_and_is_unsure(self):
        rec = self.v("CREATE FUNCTION f(a STRING) RETURNS STRING AS (IF(STARTS_WITH(a, 'x'), a, SPLIT(a, '.')[OFFSET(0)]))",
                     "CREATE FUNCTION f(a STRING) RETURNS STRING AS (IF(STARTS_WITH(a, 'y'), a, SPLIT(a, '.')[OFFSET(0)]))", "bigquery")
        self.assertEqual(rec["status"], "UNSURE")
        self.assertIn("dialect gate", rec["detail"])

    # --- DDL / scripts
    def test_ddl_and_alter_are_not_a_query_with_a_clear_reason(self):
        for old, new in (("CREATE TABLE t (a INT)", "CREATE TABLE t (a BIGINT)"),
                         ("ALTER TABLE t ADD COLUMN c TEXT;", "ALTER TABLE t ADD COLUMN c TEXT"),
                         ("DROP TABLE t", "DROP TABLE t"), ("", ""), ("-- only a comment", "-- only a comment")):
            with self.subTest(old=old):
                rec = self.v(old, new)
                self.assertEqual((rec["status"], rec["verdict"]), ("UNSURE", "unverified"))
                self.assertIn("not a query, nothing to compare", rec["detail"])
                self.assertTrue(rec["not_a_query"])
                self.assertNotIn("Pass --schema", rec["detail"])

    # --- table-less SELECT
    def test_table_less_select_is_run(self):
        self.assertEqual(self.v("SELECT 1 AS a", "SELECT 2 AS a")["status"], "FAIL_DIVERGENCE")
        self.assertEqual(self.v("SELECT 2 AS a", "SELECT 1 + 1 AS a")["status"], "PASS")
        rec = self.v("WITH c AS (SELECT 1 AS a) SELECT a FROM c", "WITH c AS (SELECT 2 AS a) SELECT a FROM c")
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE")

    def test_table_less_must_still_refuse_when_not_provably_pure(self):
        for q in ("SELECT now() AS a", "SELECT random() AS a", "SELECT CURRENT_DATE AS a", "SELECT x", "SELECT COUNT(*) FROM t",
                  "SELECT 1 FROM some_schema.tbl"):
            with self.subTest(q=q):
                rec = self.v(q, q)
                self.assertEqual((rec["status"], rec["verdict"]), ("NEEDS_SCHEMA", "unverified"))


if __name__ == "__main__":
    unittest.main()
