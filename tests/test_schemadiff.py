import importlib.util, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "schema_config"))
from fixwitness import schemadiff
from cases import CASES, M


HAS_SQLGLOT = importlib.util.find_spec("sqlglot") is not None


class SchemaDiffTests(unittest.TestCase):
    @unittest.skipUnless(HAS_SQLGLOT, "needs sqlglot")
    def test_every_benchmark_case_gets_its_label(self):
        for c in CASES:
            self.assertEqual(schemadiff.verdict(schemadiff.diff_manifests(c["old"], c["new"])), c["expected"], c["id"])

    @unittest.skipUnless(HAS_SQLGLOT, "needs sqlglot")
    def test_kinds(self):
        kinds = lambda a, b: {f.kind for f in schemadiff.diff_manifests(a, b)}
        self.assertIn("materialization_changed", kinds(M(mat="table"), M(mat="view")))
        self.assertIn("column_removed", kinds(M(code="select a, b from t"), M(code="select a from t")))
        self.assertIn("model_removed", kinds(M(), M(name="other")))
        self.assertIn("unique_key_changed", kinds(M(mat="incremental", unique_key="a"), M(mat="incremental", unique_key="b")))

    def test_select_star_is_not_guessed(self):
        self.assertEqual(schemadiff.diff_manifests(M(code="select * from t"), M(code="select a from t")), [])

    @unittest.skipUnless(HAS_SQLGLOT, "needs sqlglot")
    def test_union_and_declared_types(self):
        old = M(code="select a, b from t union all select a, b from u")
        new = M(code="select a from t union all select a from u")
        self.assertIn("column_removed", {f.kind for f in schemadiff.diff_manifests(old, new)})


if __name__ == "__main__":
    unittest.main()
