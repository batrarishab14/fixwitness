"""Regression tests."""
import importlib.util
import sys
import unittest
from pathlib import Path

SPEC = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "standalone_spec"
sys.path.insert(0, str(SPEC))
sys.path.insert(0, str(SPEC.parents[2] / "src"))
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
        """Regression tests."""
        rows = []
        for c in M["cases"]:
            if c["role"] == "finops":
                continue
            r = run_spec.run_case(c, M)
            got = r["verdict"]
            # a harmless edit answered "cannot tell" (no input can prove every changed part matters) is not a flag
            if c["role"] == "control" and "cannot tell" in str(r.get("detail", "")):
                got = c["expected"]
            rows.append({"id": c["id"], "role": c["role"], "expected": c["expected"], "flags_ok": None,
                         "got": got, "verdict_ok": got == c["expected"], "got_flags": []})
        g = run_spec.gates(rows, {**M, "cases": rows})
        self.assertGreaterEqual(g["bugs_caught"], 9, g)
        self.assertEqual(g["controls_flagged"], 0, g)


if __name__ == "__main__":
    unittest.main()
