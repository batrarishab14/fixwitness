"""Golden digest tests for generated SQL inputs and the no-op planner flag."""
import importlib.util
import json
import unittest
from pathlib import Path

from fixwitness import sqlequiv

try:
    import sqlglot  # noqa: F401
except ImportError:
    sqlglot = None
try:
    import duckdb  # noqa: F401
except ImportError:
    duckdb = None

ROOT = Path(__file__).resolve().parent.parent
GOLDEN_PATH = ROOT / "tests" / "golden" / "inputs_main_5e4becf2.json"

def _load_golden_script():
    spec = importlib.util.spec_from_file_location("golden_inputs", ROOT / "scripts" / "golden_inputs.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

gi = _load_golden_script()
SIMPLE_CASES = [
    {"id": "s1", "old": "SELECT SUM(x) AS s FROM t", "new": "SELECT COUNT(x) AS s FROM t",
     "schema": {"t": {"x": "integer"}}},
    {"id": "s2", "old": "SELECT a.k, a.v FROM a JOIN b ON a.k = b.k",
     "new": "SELECT a.k, b.w FROM a LEFT JOIN b ON a.k = b.k",
     "schema": {"a": {"k": "integer", "v": "text"}, "b": {"k": "integer", "w": "integer"}}},
    gi.CONSTRAINT_CASES[0],
]

@unittest.skipUnless(duckdb and sqlglot, "requires duckdb and sqlglot")
class GoldenInputsTest(unittest.TestCase):
    def _read_golden(self) -> dict:
        if not GOLDEN_PATH.is_file():
            self.fail(f"missing {GOLDEN_PATH}; write it on unmodified main with: "
                      "python scripts/golden_inputs.py --write tests/golden/inputs_main_5e4becf2.json")
        return json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))

    def test_golden_file_exists(self):
        self.assertIn("_meta", self._read_golden())

    def test_constraint_and_subset_digests(self):
        golden = self._read_golden()
        bench = sorted(gi.load_benchmark_cases()[0], key=lambda c: c["id"])
        step = max(1, len(bench) // 12)
        selected = list(gi.CONSTRAINT_CASES) + bench[::step][:12]
        for case in selected:
            with self.subTest(case=case["id"]):
                self.assertIn(case["id"], golden)
                self.assertEqual(gi.case_digests(case), golden[case["id"]])

    def test_faithful_to_check_equivalence(self):
        from fixwitness.constraints import parse_constraints
        for case in SIMPLE_CASES:
            with self.subTest(case=case["id"]):
                if case.get("schema_sql"):
                    schema = sqlequiv.parse_schema(case["schema_sql"], None)
                    constraints = parse_constraints(case["schema_sql"], None) or None
                else:
                    schema, constraints = case["schema"], None
                rec = sqlequiv.check_equivalence(case["old"], case["new"], schema, prove=False, constraints=constraints)
                self.assertEqual(rec["inputs_digest"], gi.case_digests(case)["digest"])

    def test_deterministic_repeated_calls(self):
        for case in SIMPLE_CASES:
            self.assertEqual(gi.case_digests(case), gi.case_digests(case))

    def test_planner_false_matches_omitted(self):
        c = SIMPLE_CASES[0]
        r_default = sqlequiv.check_equivalence(c["old"], c["new"], c["schema"], prove=False)
        r_false = sqlequiv.check_equivalence(c["old"], c["new"], c["schema"], prove=False, planner=False)
        self.assertNotIn("planner", r_default)
        self.assertNotIn("planner", r_false)
        self.assertEqual(r_default["inputs_digest"], r_false["inputs_digest"])
        r_true = sqlequiv.check_equivalence(c["old"], c["new"], c["schema"], prove=False, planner=True)
        # planner slices (LEGAL-B on) add optional keys such as budget; the SAFE keys stay
        self.assertEqual({k: r_true["planner"][k] for k in ("version", "mechanisms")}, {"version": 0, "mechanisms": []})
        self.assertEqual(r_default["inputs_digest"], r_true["inputs_digest"])

if __name__ == "__main__":
    unittest.main()
