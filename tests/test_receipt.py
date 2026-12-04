"""The receipt fields (verdict, reason_code, coverage) are the same whichever way a check is started."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fixwitness import cli, mcp_server  # noqa: E402
from fixwitness.config import load_config  # noqa: E402
from fixwitness.core import replay  # noqa: E402
from fixwitness.receipt import REASON_CODES, fields, reason_code  # noqa: E402

FIELDS = {"verdict", "reason_code", "coverage"}
ORIGINAL = textwrap.dedent("""
    import csv, sys
    rows = list(csv.DictReader(open(sys.argv[1])))
    w = csv.writer(open(sys.argv[2], "w"))
    w.writerow(["id", "amount"])
    for r in rows:
        w.writerow([r["id"], r["amount"]])
    """).lstrip()
CHANGED = ORIGINAL.replace('r["amount"]]', 'str(float(r["amount"] or 0) * 2)]')


def git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@e.invalid", *args], cwd=cwd, check=True,
                   capture_output=True)


class Entry(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name) / "repo"
        self.repo.mkdir()
        (self.repo / "job.py").write_text(ORIGINAL)
        (self.repo / "sample.csv").write_text("id,amount\n1,5\n2,6\n")
        git(self.repo, "init", "-q")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "x")
        (self.repo / "job.py").write_text(CHANGED)
        self.old = os.getcwd()
        os.chdir(self.repo)

    def tearDown(self):
        os.chdir(self.old)
        self._tmp.cleanup()

    def cli(self):
        """`fixwitness check` (changed files, as the Action runs it) and `fixwitness check job.py` (one file)."""
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            cli.main(["check", "--sample", "sample.csv", "--out-dir", "out"])
            cli.main(["check", "job.py", "--sample", "sample.csv", "--out-dir", "out_file"])
        summary = json.loads((self.repo / "out/summary.json").read_text())["checks"][0]
        proof = json.loads((self.repo / "out_file/proof.json").read_text())
        self.assertEqual(json.loads(next((self.repo / "out").rglob("proof.json")).read_text())["reason_code"],
                         proof["reason_code"])
        return summary, proof

    def mcp(self, tool):
        args = {"path": "job.py", "proof_dir": "mcp_out"}
        if tool == "prove_fix":
            args["sample_path"] = "sample.csv"
        res = mcp_server.HANDLERS[tool](args)
        structured = res["structuredContent"]
        return structured["checks"][0] if tool == "prove_change" else structured

    def test_same_field_set_everywhere(self):
        summary, proof = self.cli()
        via_fix = self.mcp("prove_fix")
        for name, d in (("cli summary", summary), ("proof.json", proof), ("mcp prove_fix", via_fix)):
            self.assertTrue(FIELDS <= set(d), f"{name} lacks {FIELDS - set(d)}")
        got = {(d["verdict"], d["reason_code"], d["coverage"]) for d in (summary, proof, via_fix)}
        self.assertEqual(len(got), 1, got)
        self.assertEqual(proof["verdict"], "FAIL")
        self.assertIn(proof["reason_code"], ("SAMPLE_DIFFERS", "INPUT_DIFFERS"))
        self.assertIn(proof["reason_code"], REASON_CODES)

    def test_changes_entry_point_matches(self):  # the GitHub Action runs this path (via `check` with no file)
        from fixwitness.changes import plan_items, run_items
        cfg = load_config(None, {"sample": "sample.csv"})
        items, _ = plan_items(cfg)
        entry = run_items(cfg, items)["checks"][0]
        self.assertTrue(FIELDS <= set(entry))
        self.assertEqual(entry["reason_code"], fields(entry["_proof"])["reason_code"])

    def test_report_prints_the_reason_code(self):
        _, proof = self.cli()
        self.assertIn(f"Reason code: `{proof['reason_code']}`", (self.repo / "out_file" / "report.md").read_text())


class Derivation(unittest.TestCase):
    def test_codes(self):
        base = {"security": {}, "behavior": {"identical": 3, "changed": 0}, "differences": []}
        self.assertEqual(reason_code({**base, "verdict": "PASS"}), "NO_DIFFERENCE")
        self.assertEqual(reason_code({**base, "verdict": "REVIEW"}), "EDGE_CASE_ONLY")
        d = {"kind": "valid", "value": "<sample as given>"}
        self.assertEqual(reason_code({**base, "verdict": "FAIL", "differences": [d]}), "SAMPLE_DIFFERS")
        self.assertEqual(reason_code({**base, "verdict": "FAIL", "differences": [{"kind": "valid", "value": "x"}]}),
                         "INPUT_DIFFERS")
        ex = {"findings": [{"kind": "column-empty", "name": "c"}], "exercisable": False}
        p = {**base, "verdict": "INCONCLUSIVE", "exercise": ex}
        self.assertEqual(reason_code(p), "NOT_EXERCISABLE")
        self.assertIn("not exercisable", fields(p)["coverage"])

    def test_old_proof_has_the_fields_derived_and_still_replays(self):
        with tempfile.TemporaryDirectory() as t:
            repo = Path(t)
            (repo / "job.py").write_text(ORIGINAL)
            (repo / "sample.csv").write_text("id,amount\n1,5\n2,6\n")
            old = os.getcwd()
            try:
                os.chdir(repo)
                with contextlib.redirect_stdout(io.StringIO()):
                    cli.main(["check", "--before", "job.py", "--after", "job.py", "--sample", "sample.csv",
                              "--out-dir", "out"])
                path = next(Path("out").rglob("proof.json"))
                proof = json.loads(path.read_text())
                for k in ("reason_code", "coverage"):  # a proof made before these existed
                    proof.pop(k)
                self.assertEqual(fields(proof)["reason_code"], "NO_DIFFERENCE")
                self.assertTrue(replay(proof)["reproduced"])
            finally:
                os.chdir(old)


if __name__ == "__main__":
    unittest.main()
