"""Two unaliased subqueries in one FROM used to crash `verify` (sqlglot OptimizeError); it must end as UNVERIFIED."""
import importlib.util
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
HAVE = importlib.util.find_spec("sqlglot") is not None


@unittest.skipUnless(HAVE, "needs sqlglot")
class UnaliasedSubqueries(unittest.TestCase):
    def test_inference_refuses_instead_of_crashing(self):
        from fixwitness.standalone import InferenceError, infer_sql_schema
        for sql in ("SELECT a FROM (SELECT a FROM t), (SELECT b FROM u)",
                    "SELECT a FROM (SELECT a FROM t) CROSS JOIN (SELECT b FROM u)",
                    "SELECT x FROM UNNEST([1, 2]) CROSS JOIN UNNEST([3])"):
            with self.subTest(sql=sql):
                with self.assertRaises(InferenceError):
                    infer_sql_schema(sql, dialect="bigquery")

    def test_verify_cli_gives_unverified(self):
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d, "a.sql"), Path(d, "b.sql")
            a.write_text("SELECT a FROM (SELECT a FROM t), (SELECT b FROM u)")
            b.write_text("SELECT a FROM (SELECT a FROM t), (SELECT b FROM u) WHERE a > 0")
            r = subprocess.run([sys.executable, "-m", "fixwitness", "verify", str(a), str(b), "--dialect", "bigquery", "--json"],
                               capture_output=True, text=True, env={"PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"), "PATH": ""})
            self.assertNotIn("unexpected", r.stdout + r.stderr)
            self.assertIn('"verdict": "unverified"', r.stdout)


if __name__ == "__main__":
    unittest.main()
