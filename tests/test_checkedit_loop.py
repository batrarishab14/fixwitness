"""Tests for check_edit AI-edit loop contract, CLI, MCP, and parity."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from fixwitness import checkedit
from fixwitness.mcp_server import handle
try:
    from test_checkedit import _repo, EX, HAVE
except ImportError:  # run as tests.test_checkedit_loop
    from tests.test_checkedit import _repo, EX, HAVE


class LoopBlockUnitTests(unittest.TestCase):
    def test_six_cells_preserve_and_change(self):
        cases = [
            ("preserve", "SAME", "x", "accept"),
            ("preserve", "DIFFERS", "x", "retry"),
            ("preserve", "UNVERIFIED", "x", "stop_and_report"),
            ("change", "SAME", "x", "retry"),
            ("change", "DIFFERS", "x", "report_change"),
            ("change", "UNVERIFIED", "x", "stop_and_report"),
        ]
        for intent, status, expect, expected_action in cases:
            res = {"status": status, "fix": "check schema"}
            blk = checkedit.loop_block(res, intent, expect)
            self.assertEqual(blk["action"], expected_action)
            self.assertEqual(blk["intent"], intent)
            self.assertEqual(blk["expect"], expect)
            self.assertIn("next_step", blk)

    def test_change_missing_or_blank_expect(self):
        for exp in (None, "", "  "):
            self.assertEqual(checkedit.loop_block({"status": "DIFFERS"}, "change", exp)["action"], "retry")
            self.assertEqual(checkedit.loop_block({"status": "SAME"}, "change", exp)["action"], "retry")
            self.assertEqual(checkedit.loop_block({"status": "UNVERIFIED", "fix": "f"}, "change", exp)["action"], "stop_and_report")

    def test_unknown_intent(self):
        blk = checkedit.loop_block({"status": "SAME"}, "bogus", None)
        self.assertEqual(blk["action"], "retry")
        self.assertIn("preserve", blk["next_step"])
        self.assertIn("change", blk["next_step"])

    def test_intent_none_omits_loop_key_on_missing_file(self):
        res = checkedit.check_edit("/nonexistent/path/missing.sql", intent=None)
        self.assertEqual(res["status"], "UNVERIFIED")
        self.assertNotIn("loop", res)


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class CheckEditLoopEngineTests(unittest.TestCase):
    def setUp(self):
        self.d = _repo({
            "q.sql": (EX / "old.sql").read_text(encoding="utf-8"),
            "schema.sql": (EX / "schema.sql").read_text(encoding="utf-8"),
        })
        self.addCleanup(shutil.rmtree, self.d, True)

    def _run_cli(self, extra_args):
        cmd = [sys.executable, "-m", "fixwitness", "check-edit", str(self.d / "q.sql"), "--json"] + extra_args
        return subprocess.run(cmd, capture_output=True, text=True)

    def test_wrong_edit_preserve_differs_retry_exit_1(self):
        (self.d / "q.sql").write_text((EX / "wrong_edit.sql").read_text(encoding="utf-8"))
        proc = self._run_cli(["--intent", "preserve", "--out-dir", str(self.d / "out")])
        self.assertEqual(proc.returncode, 1)
        data = json.loads(proc.stdout)
        self.assertEqual(data["status"], "DIFFERS")
        self.assertEqual(data["loop"]["action"], "retry")

    def test_correct_edit_preserve_accept(self):
        (self.d / "q.sql").write_text((EX / "correct_edit.sql").read_text(encoding="utf-8"))
        res = checkedit.check_edit(str(self.d / "q.sql"), out_dir=str(self.d / "out"), intent="preserve")
        self.assertEqual(res["status"], "SAME")
        self.assertEqual(res["loop"]["action"], "accept")

    def test_wrong_edit_change_with_expect_report_change(self):
        (self.d / "q.sql").write_text((EX / "wrong_edit.sql").read_text(encoding="utf-8"))
        res = checkedit.check_edit(str(self.d / "q.sql"), out_dir=str(self.d / "out"), intent="change", expect="x")
        self.assertEqual(res["status"], "DIFFERS")
        self.assertEqual(res["loop"]["action"], "report_change")

    def test_correct_edit_change_with_expect_retry(self):
        (self.d / "q.sql").write_text((EX / "correct_edit.sql").read_text(encoding="utf-8"))
        res = checkedit.check_edit(str(self.d / "q.sql"), out_dir=str(self.d / "out"), intent="change", expect="x")
        self.assertEqual(res["status"], "SAME")
        self.assertEqual(res["loop"]["action"], "retry")

    def test_cli_and_mcp_parity_on_same_repo(self):
        (self.d / "q.sql").write_text((EX / "wrong_edit.sql").read_text(encoding="utf-8"))
        tmp1 = Path(tempfile.mkdtemp())
        tmp2 = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp1, True)
        self.addCleanup(shutil.rmtree, tmp2, True)
        proc = subprocess.run(
            [
                sys.executable, "-m", "fixwitness", "check-edit", str(self.d / "q.sql"),
                "--json", "--intent", "preserve", "--seed", "1337", "--out-dir", str(tmp1),
            ],
            capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 1)  # DIFFERS exits 1
        cli_res = json.loads(proc.stdout)
        mcp_resp = handle({
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "check_edit",
                "arguments": {
                    "path": str(self.d / "q.sql"),
                    "proof_dir": str(tmp2),
                },
            },
        })
        mcp_res = mcp_resp["result"]["structuredContent"]
        for key in ("status", "old_result", "new_result", "input_tables"):
            self.assertEqual(cli_res.get(key), mcp_res.get(key))
        self.assertEqual(cli_res["loop"]["action"], mcp_res["loop"]["action"])
