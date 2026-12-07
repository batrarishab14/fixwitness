import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from fixwitness.prcomment import MARKER, build  # noqa: E402


class Comment(unittest.TestCase):
    def folder(self, verdict, **proof):
        t = Path(tempfile.mkdtemp())
        sub = t / "job.py"
        (sub / "repro" / "001").mkdir(parents=True)
        (sub / "repro" / "001" / "input.json").write_text(json.dumps({"tables": {"orders": "id,amount\n1,\n"}}))
        (sub / "repro" / "001" / "original.csv").write_text("id,total\n1,0\n")
        (sub / "repro" / "001" / "fix.csv").write_text("id,total\n")
        p = {"verdict": verdict, "reasons": ["the output changed"], "differences": [
            {"id": "001", "kind": "valid", "explanation": "If an amount is empty, the total drops a row", "shrunk": True}],
            "reason_code": "SAMPLE_DIFFERS", "coverage": None, **proof}
        (sub / "proof.json").write_text(json.dumps(p))
        (t / "summary.json").write_text(json.dumps({"verdict": verdict, "checks": [
            {"target": "job.py", "kind": "script", "verdict": verdict, "proof": str(sub / "proof.json")}]}))
        return t

    def test_answer_comes_first(self):
        text = build(self.folder("FAIL"), "FULL REPORT")
        lines = text.splitlines()
        self.assertEqual(lines[0], MARKER)
        self.assertEqual(lines[1], "## fixwitness: **FAIL**")
        self.assertLess(text.index("amount is empty"), text.index("FULL REPORT"))
        self.assertIn("**Counterexample**", text)
        self.assertIn("-- orders\nid,amount\n1,", text)
        self.assertIn("| `1,0` | `(no rows)` |", text)
        self.assertIn("fixwitness replay", text)
        for word in ("**PASS**", "**REVIEW**", "**FAIL**"):
            self.assertIn(word, text)

    def test_pass_shows_coverage_not_reproduce(self):
        text = build(self.folder("PASS", reason_code="NO_DIFFERENCE", reasons=[], differences=[],
                                 coverage="not exercisable with this data"))
        self.assertIn("**Coverage:** not exercisable", text)
        self.assertNotIn("Replay:", text)
        self.assertNotIn("Counterexample", text)

    def test_missing_repro_files_do_not_break(self):
        t = self.folder("FAIL")
        import shutil
        shutil.rmtree(t / "job.py" / "repro")
        text = build(t)
        self.assertIn("fixwitness: **FAIL**", text)
        self.assertNotIn("Counterexample", text)

    def test_limits_and_scope_shown(self):
        text = build(self.folder("FAIL", behavior={"valid_inputs": 10, "identical": 8, "changed": 2},
                                 limitations=["This is differential testing, not a formal proof of equivalence."]))
        self.assertIn("10 generated inputs compared old vs new: 8 identical, 2 changed", text)
        self.assertIn("**Not covered:**", text)


class ActionArtifact(unittest.TestCase):
    def test_artifact_keeps_the_smallest_input(self):
        """The comment points at .fixwitness/.../repro/<case>/input*; the uploaded artifact must contain it."""
        action = (Path(__file__).resolve().parents[1] / "action.yml").read_text(encoding="utf-8")
        self.assertIn(".fixwitness/**/repro/**", action)


if __name__ == "__main__":
    unittest.main()
