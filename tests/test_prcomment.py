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

    def test_pass_shows_coverage_and_replay(self):
        text = build(self.folder("PASS", reason_code="NO_DIFFERENCE", reasons=[], differences=[],
                                 coverage="not exercisable with this data"))
        self.assertIn("**Coverage:** not exercisable", text)
        self.assertIn("Replay: `fixwitness replay", text)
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


class Card(unittest.TestCase):
    def test_pass_card_says_n_seed_replay_and_limit(self):
        from fixwitness.proofcard import card_lines
        p = {"verdict": "PASS", "behavior": {"valid_inputs": 47, "identical": 47, "changed": 0}, "config": {"seed": 7}}
        c = card_lines(p, "x/proof.json", "m.sql")
        self.assertIn("all 47 generated inputs, seed 7", c[0])
        self.assertIn("Not a formal proof", c[1])
        self.assertEqual(c[2], "Replay: fixwitness replay x/proof.json")

    def test_fail_card_has_counts_and_replay(self):
        from fixwitness.proofcard import card_lines
        p = {"verdict": "FAIL", "behavior": {"valid_inputs": 47, "identical": 40, "changed": 7}, "config": {"seed": 1}}
        c = card_lines(p, "x/proof.json")
        self.assertIn("differs from the base version on 7 of 47", c[0])
        self.assertTrue(c[-1].startswith("Replay:"))

    def test_inconclusive_claims_nothing(self):
        from fixwitness.proofcard import card_lines
        c = card_lines({"verdict": "INCONCLUSIVE", "reasons": ["not exercisable"]}, "p.json")
        self.assertEqual(len(c), 1)
        self.assertNotIn("Replay", c[0])

    def test_comment_has_card_and_bump_note(self):
        t = Comment().folder("PASS", reason_code="NO_DIFFERENCE", reasons=[], differences=[],
                             behavior={"valid_inputs": 10, "identical": 10, "changed": 0}, config={"seed": 3})
        text = build(t, bump="Dependabot")
        self.assertIn("> Same output as the base version on all 10 generated inputs, seed 3", text)
        self.assertIn("Replay: `fixwitness replay", text)
        self.assertIn("This is a Dependabot dependency update", text)
        self.assertIn("did not run your code on the new library version", text)

    def test_bump_with_nothing_checked_says_so(self):
        t = Path(tempfile.mkdtemp())
        text = build(t, bump="Renovate")
        self.assertIn("nothing was compared", text)

    def test_bump_kind(self):
        from fixwitness.prcomment import bump_kind
        self.assertEqual(bump_kind("dependabot[bot]", ""), "Dependabot")
        self.assertEqual(bump_kind("x", "renovate/duckdb-1.x"), "Renovate")
        self.assertEqual(bump_kind("alice", "fix-sql"), "")


class ActionArtifact(unittest.TestCase):
    def test_artifact_keeps_the_smallest_input(self):
        """The comment points at .fixwitness/.../repro/<case>/input*; the uploaded artifact must contain it."""
        action = (Path(__file__).resolve().parents[1] / "action.yml").read_text(encoding="utf-8")
        self.assertIn(".fixwitness/**/repro/**", action)


if __name__ == "__main__":
    unittest.main()
