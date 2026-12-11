"""`fixwitness verify --help` and the README's "Check one change" section list the same statuses and exit codes."""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATUSES = ("PASS", "FAIL_DIVERGENCE", "ORDER_DIVERGENCE", "NEEDS_SCHEMA", "UNSURE")


class VerifyDocsTest(unittest.TestCase):
    def test_help_lists_every_sql_status_with_exit_codes(self):
        out = subprocess.run([sys.executable, "-m", "fixwitness", "verify", "--help"], capture_output=True, text=True,
                             env={"PYTHONPATH": str(ROOT / "src"), "PATH": "/usr/bin:/bin"}, cwd=ROOT).stdout
        for s in STATUSES:
            self.assertIn(s, out)
        self.assertIn("FAIL_DIVERGENCE 1", out)
        self.assertIn("--emit-repro", out)

    def test_readme_section_lists_every_status(self):
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        start = text.index("## Check one change: `fixwitness verify`")
        section = text[start:text.index("## One command for the whole change", start)]
        for s in STATUSES:
            self.assertIn(f"`{s}`", section)
        self.assertNotIn("illustrative", section)


if __name__ == "__main__":
    unittest.main()
