"""Regression tests."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

try:
    import duckdb  # noqa: F401
    import sqlglot  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

from fixwitness import standalone

STG = "SELECT order_id, customer_id, amount FROM raw_orders"
ORDERS = "SELECT customer_id, SUM(amount) AS total_amount FROM stg_orders GROUP BY customer_id"
OLD = "SELECT customer_id, total_amount FROM orders"
NEW = "SELECT customer_id, SUM(amount) AS total_amount FROM stg_orders GROUP BY customer_id"


def manifest(tmp: Path, models: dict, roots: dict | None = None) -> str:
    """models: name -> (raw_code, [names it reads]); roots: name -> 'seed' | 'source'."""
    nodes, sources = {}, {}
    uid = {}
    for n, kind in (roots or {}).items():
        uid[n] = f"{kind}.p.{n}"
    for n in models:
        uid[n] = f"model.p.{n}"
    for n, kind in (roots or {}).items():
        d = {"name": n, "unique_id": uid[n], "resource_type": kind, "identifier": n}
        (sources if kind == "source" else nodes)[uid[n]] = d
    for n, (sql, reads) in models.items():
        nodes[uid[n]] = {"name": n, "unique_id": uid[n], "resource_type": "model", "raw_code": sql,
                         "depends_on": {"nodes": [uid[r] for r in reads if r in uid]}}
    path = tmp / "manifest.json"
    path.write_text(json.dumps({"nodes": nodes, "sources": sources}), encoding="utf-8")
    return str(path)


def run(old, new, mpath, flag=True, **kw):
    return standalone.verify_sql(old, new, manifest_old=mpath, shared_lineage=flag, **kw)


@unittest.skipUnless(HAVE, "requires duckdb and sqlglot")
class SharedLineageTest(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.tmp = Path(self._t.name)
        self.addCleanup(self._t.cleanup)
        self.m = manifest(self.tmp, {"stg_orders": (STG, ["raw_orders"]), "orders": (ORDERS, ["stg_orders"])},
                          {"raw_orders": "seed"})

    def test_chain_refactor_passes_on_and_note(self):
        rec = run(OLD, NEW, self.m)
        self.assertEqual(rec["status"], "PASS", rec.get("detail"))
        self.assertTrue(rec["shared_lineage"])
        self.assertIn("shared lineage: inputs generated for root tables only (raw_orders); derived models computed from them",
                      rec["notes"])

    def test_flag_off_independent_inputs_still_diverge(self):
        # today's behaviour on the same pair: orders and stg_orders get unrelated data, a false divergence
        rec = run(OLD, NEW, self.m, flag=False)
        self.assertNotIn("shared_lineage", rec)
        self.assertNotEqual(rec["status"], "PASS")

    def test_genuine_edit_caught(self):
        bad = NEW.replace("SUM(amount)", "SUM(amount + 1)")
        self.assertEqual(run(OLD, bad, self.m)["status"], "FAIL_DIVERGENCE")

    def test_root_only_inputs(self):
        rec = run(OLD, NEW, self.m)
        self.assertEqual(set(rec["schema"]), {"raw_orders"})

    def test_proof_replays(self):
        from fixwitness import sqlequiv
        rec = run(OLD, NEW, self.m)
        ok, why = sqlequiv.replay_proof(rec)
        self.assertTrue(ok, why)
        self.assertIn("raw_orders", rec["old"]["sql"])
        self.assertNotIn("FROM orders", rec["old"]["sql"])

    def test_unrelated_reads_change_nothing(self):
        # both sides read the same tables and none is built from another: same record as without the flag
        old, new = "SELECT customer_id FROM orders", "SELECT customer_id FROM orders WHERE total_amount > 0"
        on, off = run(old, new, self.m), run(old, new, self.m, flag=False)
        self.assertIn("no table the queries read is built from another", " ".join(on["notes"]))
        for k in ("status", "verdict", "inputs_digest", "inputs_run"):
            self.assertEqual(on.get(k), off.get(k), k)
        self.assertEqual(on["old"]["sql"], off["old"]["sql"])

    def test_unknown_lineage_unsure(self):
        rec = run(OLD, "SELECT customer_id, total_amount FROM mystery_upstream", self.m)
        self.assertEqual(rec["status"], "UNSURE")
        self.assertIn("lineage of mystery_upstream is unknown", rec["detail"])
        self.assertTrue(rec["detail"].startswith("nothing was run"))

    def test_no_graph_unsure(self):
        rec = standalone.verify_sql(OLD, NEW, shared_lineage=True)
        self.assertEqual(rec["status"], "UNSURE")
        self.assertIn("(no dbt graph); pass --dbt-parse or a manifest", rec["detail"])

    def test_cycle_unsure(self):
        m = manifest(self.tmp, {"a": ("SELECT x FROM b", ["b"]), "b": ("SELECT x FROM a", ["a"])})
        rec = run("SELECT x FROM a", "SELECT x FROM b", m)
        self.assertEqual(rec["status"], "UNSURE")
        self.assertIn("cycle", rec["detail"])

    def test_diamond_is_not_a_cycle(self):
        m = manifest(self.tmp, {
            "base": ("SELECT id, v FROM raw", ["raw"]),
            "left_": ("SELECT id, v FROM base", ["base"]),
            "right_": ("SELECT id, v + 0 AS v FROM base", ["base"]),
            "top": ("SELECT l.id, l.v FROM left_ l JOIN right_ r ON l.id = r.id", ["left_", "right_"]),
        }, {"raw": "source"})
        rec = run("SELECT id, v FROM top", "SELECT id, v FROM top", m)
        self.assertNotEqual(rec["status"], "UNSURE", rec.get("detail"))

    def test_seed_is_a_root(self):
        rec = run("SELECT customer_id, SUM(amount) AS t FROM stg_orders GROUP BY customer_id",
                  "SELECT customer_id, SUM(amount) AS t FROM raw_orders GROUP BY customer_id", self.m)
        self.assertEqual(rec["status"], "PASS", rec.get("detail"))
        self.assertEqual(set(rec["schema"]), {"raw_orders"})

    def test_unrenderable_model_kept_opaque_when_upstream_not_read(self):
        m = manifest(self.tmp, {"stg": ("SELECT {{ nope.x() }} FROM raw", ["raw"])}, {"raw": "source"})
        rec = run("SELECT id FROM stg", "SELECT id FROM stg", m)
        self.assertNotEqual(rec["status"], "UNSURE", rec.get("detail"))

    def test_unrenderable_model_with_upstream_read_is_unsure(self):
        m = manifest(self.tmp, {"stg": ("SELECT {{ nope.x() }} AS id FROM raw", ["raw"])}, {"raw": "source"})
        rec = run("SELECT id FROM stg", "SELECT id FROM raw", m)
        self.assertEqual(rec["status"], "UNSURE")
        self.assertIn("could not be rendered", rec["detail"])


@unittest.skipUnless(HAVE, "requires duckdb and sqlglot")
class FlagOffTest(unittest.TestCase):
    CASES = [("SELECT SUM(x) AS s FROM t", "SELECT COUNT(x) AS s FROM t"),
             ("SELECT a.k, a.v FROM a JOIN b ON a.k = b.k", "SELECT a.k, b.w FROM a LEFT JOIN b ON a.k = b.k"),
             ("SELECT id FROM t WHERE x > 1", "SELECT id FROM t WHERE x >= 1")]

    def test_flag_off_record_equals_default(self):
        for old, new in self.CASES:
            with self.subTest(old=old):
                a = standalone.verify_sql(old, new)
                b = standalone.verify_sql(old, new, shared_lineage=False)
                self.assertEqual(json.dumps(a, sort_keys=True, default=repr), json.dumps(b, sort_keys=True, default=repr))
                self.assertNotIn("shared_lineage", b)

    def test_flag_off_never_loads_the_module(self):
        code = ("import sys; from fixwitness import standalone; standalone.verify_sql('SELECT 1 AS a FROM t', 'SELECT 2 AS a FROM t');"
                "sys.exit(1 if 'fixwitness.sharedlineage' in sys.modules else 0)")
        self.assertEqual(subprocess.run([sys.executable, "-I", "-c", code]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
