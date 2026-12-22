"""scripts/action_models.py: changed-model discovery, verdict mapping and the summary table (no fixwitness run)."""
import importlib.util
import subprocess
import tempfile
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("action_models", Path(__file__).resolve().parent.parent / "scripts" / "action_models.py")
am = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(am)


class ActionModelsTest(unittest.TestCase):
    def test_verdict_mapping(self):
        self.assertEqual([am.map_verdict(v) for v in ("PASS", "FAIL", "REVIEW", "INCONCLUSIVE")],
                         ["PASS", "FAIL", "UNSURE", "UNSURE"])

    def test_render_table(self):
        rows = [{"model": "m/a.sql", "verdict": "PASS", "reason": "NO_DIFFERENCE", "lines": [], "tail": []},
                {"model": "m/b.sql", "verdict": "FAIL", "reason": "SAMPLE_DIFFERS", "lines": ["- row 2: 1 -> 2"], "tail": []}]
        text = am.render(rows, ["m/c.sql"])
        self.assertIn("| `m/a.sql` | PASS |", text)
        self.assertIn("| `m/b.sql` | FAIL |", text)
        self.assertIn("| `m/c.sql` | UNSURE | new model", text)
        self.assertIn("### Counterexample: `m/b.sql`", text)
        self.assertIn("- row 2: 1 -> 2", text)

    def test_changed_models(self):
        with tempfile.TemporaryDirectory() as d:
            def g(*a):
                subprocess.run(["git", "-c", "user.email=a@b", "-c", "user.name=x", *a], cwd=d, check=True, capture_output=True)
            g("init", "-q")
            (Path(d) / "m").mkdir()
            (Path(d) / "m" / "a.sql").write_text("select 1")
            (Path(d) / "m" / "n.txt").write_text("x")
            g("add", "-A"); g("commit", "-qm", "base")
            (Path(d) / "m" / "a.sql").write_text("select 2")
            (Path(d) / "m" / "n.txt").write_text("y")
            (Path(d) / "m" / "b.sql").write_text("select 3")
            g("add", "-A")
            import os
            old = os.getcwd(); os.chdir(d)
            try:
                self.assertEqual(am.changed_models("m", "HEAD"), (["m/a.sql"], ["m/b.sql"]))
            finally:
                os.chdir(old)


if __name__ == "__main__":
    unittest.main()
