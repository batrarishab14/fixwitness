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


if __name__ == "__main__":
    unittest.main()
