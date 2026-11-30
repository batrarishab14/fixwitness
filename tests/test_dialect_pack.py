"""Structure checks for benchmark/dialects (the dialect migration pack). No warehouse and no fixwitness run needed."""
import importlib.util
import json
import unittest
from pathlib import Path

PACK = Path(__file__).resolve().parent.parent / "benchmark" / "dialects"
CASES = sorted((PACK / "cases").glob("*.json"))


def _have(name):
    return importlib.util.find_spec(name) is not None


class DialectPackTests(unittest.TestCase):
    def test_pack_has_cases(self):
        self.assertGreaterEqual(len(CASES), 20)

    def test_every_case_is_complete(self):
        for path in CASES:
            with self.subTest(case=path.stem):
                c = json.loads(path.read_text())
                for k in ("id", "pitfall", "after_dialect", "status", "before_sql", "correct_sql", "wrong_sql", "citations"):
                    self.assertIn(k, c)
                self.assertEqual(c["id"], path.stem)
                self.assertIn(c["after_dialect"], ("databricks", "bigquery"))
                self.assertIn(c["status"], ("cited", "citation_pending"))
                if c["status"] == "cited":
                    vendors = {x["vendor"] for x in c["citations"]}
                    self.assertTrue({"snowflake", c["after_dialect"]} <= vendors, "a cited case needs a citation for both sides")
                    for x in c["citations"]:
                        self.assertTrue(x["url"].startswith("https://") and x["documented_behaviour"])

    @unittest.skipUnless(_have("duckdb") and _have("sqlglot"), "needs duckdb and sqlglot")
    def test_baselines_and_probes_run(self):
        spec = importlib.util.spec_from_file_location("dialect_run", PACK / "run.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        case = json.loads((PACK / "cases" / "datediff_dbx.json").read_text())
        self.assertEqual(m.baselines(case, "correct"), {"totals": "same", "once": "same"})
        self.assertEqual(m.baselines(case, "wrong")["once"], "differs")
        probes = [m.probe(p) for p in json.loads((PACK / "probes.json").read_text())]
        self.assertTrue(all("match" in p for p in probes))


if __name__ == "__main__":
    unittest.main()
