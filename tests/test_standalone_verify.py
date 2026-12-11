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

    def test_infer_cte_struct_and_unnest(self):
        from fixwitness.standalone import infer_sql_schema, verify_sql
        old = "with c as (select o.* from orders o), u as (select id, amount from c union all select order_id as id, total as amount from archive) select id from u where amount > 10"
        new = "with c as (select o.* from orders o), u as (select id, amount from c union all select order_id as id, total as amount from archive) select id from u where amount >= 10"
        rec = verify_sql(old, new)
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE")
        schema_struct, _ = infer_sql_schema("select u.profile.email, address.city from users u")
        self.assertEqual(set(schema_struct["users"].keys()), {"profile", "address"})
        schema_unnest, _ = infer_sql_schema("select id, tag, item.price from events, unnest(events.tags) as t(tag), unnest(events.items) as item")
        self.assertEqual(schema_unnest["events"]["id"], "integer")
        self.assertEqual(set(schema_unnest["events"].keys()), {"id", "tags", "items"})

    def test_no_real_table_returns_needs_schema(self):
        from fixwitness.standalone import verify_sql
        for q in (
            "select * from external_query('conn', 'select 1')",
            "declare x int64 default 1; select x;",
            "select @param_val",
            "select id from :table_param",
            'select a from ""',
        ):
            with self.subTest(query=q):
                self.assertEqual(verify_sql(q, q)["status"], "NEEDS_SCHEMA")

    def test_unqualified_column_unique_owner_vs_ambiguous(self):
        from fixwitness.standalone import verify_sql
        ok_old = "with c as (select id, total from orders) select c.id, customer_name from c join customers b on c.id = b.customer_id where total > 0"
        ok_new = "with c as (select id, total from orders) select c.id, customer_name from c join customers b on c.id = b.customer_id where total >= 0"
        self.assertEqual(verify_sql(ok_old, ok_new)["status"], "FAIL_DIVERGENCE")
        amb = "with c as (select id, total from orders) select c.id, total from c join customers b on c.id = b.customer_id"
        self.assertEqual(verify_sql(amb, amb)["status"], "NEEDS_SCHEMA")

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
