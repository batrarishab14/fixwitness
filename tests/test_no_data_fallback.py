"""A changed SQL file with no sample data gets a verdict (FAIL on a difference; never PASS on guessed types)."""
import pytest
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fixwitness import changes  # noqa: E402


def git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@e.invalid", *args], cwd=cwd, check=True,
                   capture_output=True)


class NoDataFallback(unittest.TestCase):
    def repo(self, old: str, new: str) -> Path:
        d = Path(tempfile.mkdtemp())
        git(d, "init", "-q")
        (d / "q.sql").write_text(old + "\n")
        git(d, "add", ".")
        git(d, "commit", "-qm", "base")
        (d / "q.sql").write_text(new + "\n")
        return d

    def check(self, d: Path):
        from fixwitness.config import Config
        from fixwitness.changes import plan_items
        cwd = os.getcwd()
        os.chdir(d)
        try:
            cfg = Config(base_dir=d)
            items, _ = plan_items(cfg)
            return changes.run_items(cfg, items)["checks"]
        finally:
            os.chdir(cwd)

    @pytest.mark.needs("duckdb", "sqlglot")
    def test_difference_is_fail(self):
        d = self.repo("select customer, count(*) as n from orders group by customer",
                      "select customer, count(amount) as n from orders group by customer")
        (r,) = self.check(d)
        self.assertEqual(r["verdict"], "FAIL", r)
        self.assertIn("inferred", r["reason"])

    @pytest.mark.needs("duckdb", "sqlglot")
    def test_equivalent_rewrite_is_not_pass(self):
        d = self.repo("select customer, count(*) as n from orders group by customer",
                      "select customer, count(*) as n from orders group by customer order by customer")
        (r,) = self.check(d)
        self.assertEqual(r["verdict"], "INCONCLUSIVE", r)
        self.assertIn("not a PASS", r["reason"])


if __name__ == "__main__":
    unittest.main()
