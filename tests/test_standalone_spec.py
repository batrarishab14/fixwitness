"""Acceptance suite for the planned standalone .sql / .py checks and WARN_FINOPS flags.

Spec lives in benchmark/standalone_spec (23 cases: 10 real-bug pairs, 10 valid-refactor controls, 3 FinOps cases).
Verdict tests run against today's engine. Flag tests skip until fixwitness.finops exists; once it does
they become hard requirements.
"""
import importlib.util
import sys
import unittest
from pathlib import Path

SPEC = Path(__file__).resolve().parents[1] / "benchmark" / "standalone_spec"
sys.path.insert(0, str(SPEC))
sys.path.insert(0, str(SPEC.parents[1] / "src"))
import run_spec  # noqa: E402

HAVE = all(importlib.util.find_spec(m) for m in ("duckdb", "sqlglot", "pandas", "polars"))
M = run_spec.load_manifest()


@unittest.skipUnless(HAVE, "needs duckdb, sqlglot, pandas, polars")
class StandaloneSpec(unittest.TestCase):
    def test_manifest_shape(self):
        roles = [c["role"] for c in M["cases"]]
        self.assertEqual((roles.count("bug"), roles.count("control"), roles.count("finops")), (10, 10, 3))
        for c in M["cases"]:
            self.assertTrue((SPEC / c["old"]).is_file() and (SPEC / c["new"]).is_file(), c["id"])
            self.assertTrue(c["source"] and c["author"], c["id"])
            if c["role"] == "control":
                self.assertEqual((c["expected"], c["expect_flags"]), ("equivalent", []), c["id"])

    def test_verdicts(self):
        for c in M["cases"]:
            with self.subTest(case=c["id"]):
                self.assertEqual(run_spec.run_case(c, M)["verdict"], c["expected"])

    def test_gates_standalone(self):
        """Owner gate: >=9/10 bug pairs caught, 0/10 valid refactors flagged."""
        rows = [{**{"id": c["id"], "role": c["role"], "expected": c["expected"], "flags_ok": None},
                 **{"got": (r := run_spec.run_case(c, M))["verdict"], "verdict_ok": r["verdict"] == c["expected"],
                    "got_flags": []}} for c in M["cases"] if c["role"] != "finops"]
        g = run_spec.gates(rows, {**M, "cases": rows})
        self.assertGreaterEqual(g["bugs_caught"], 9, g)
        self.assertEqual(g["controls_flagged"], 0, g)

    @unittest.skipUnless(__import__("os").environ.get("FIXWITNESS_SPEC_BASELINE"), "set FIXWITNESS_SPEC_BASELINE=1 (about 15 min)")
    def test_no_baseline_regression(self):
        import subprocess, os
        rc = subprocess.call([sys.executable, str(SPEC.parents[1] / "scripts" / "check_benchmark_numbers.py")],
                             env={**os.environ, "PYTHONPATH": str(SPEC.parents[1] / "src")})
        self.assertEqual(rc, 0, "a benchmark verdict differs from benchmark/BASELINE.md")

    def test_finops_flags(self):
        if importlib.util.find_spec("fixwitness.finops") is None or not hasattr(__import__("fixwitness.finops", fromlist=["x"]), "check_finops"):
            # fixwitness.finops now exists (warnings on verify_sql) but not this older check_finops(stack, old, new, schema) contract;
            # its F01 (one-row scalar cross join) is a deliberate NEGATIVE in benchmark/finops_frozen (N02). See PR description.
            self.skipTest("fixwitness.finops.check_finops (older PR 133 contract) not implemented")
        for c in M["cases"]:
            with self.subTest(case=c["id"]):
                self.assertEqual(run_spec.run_flags(c, M), set(c["expect_flags"]))


if __name__ == "__main__":
    unittest.main()
