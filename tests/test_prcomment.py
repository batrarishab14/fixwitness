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
        (sub / "repro" / "001" / "input.csv").write_text("id\n1\n")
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
        self.assertIn("Smallest input:", text)
        self.assertIn("fixwitness replay", text)
        for word in ("**PASS**", "**REVIEW**", "**FAIL**"):
            self.assertIn(word, text)

    def test_pass_shows_coverage_not_reproduce(self):
        text = build(self.folder("PASS", reason_code="NO_DIFFERENCE", reasons=[], differences=[],
                                 coverage="not exercisable with this data"))
        self.assertIn("Coverage: not exercisable", text)
        self.assertNotIn("Reproduce:", text)


class ActionArtifact(unittest.TestCase):
    def test_artifact_keeps_the_smallest_input(self):
        """The comment points at .fixwitness/.../repro/<case>/input*; the uploaded artifact must contain it."""
        action = (Path(__file__).resolve().parents[1] / "action.yml").read_text(encoding="utf-8")
        self.assertIn(".fixwitness/**/repro/**", action)


if __name__ == "__main__":
    unittest.main()
