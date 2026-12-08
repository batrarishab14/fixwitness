"""Failures found by running the CLI on public dbt projects: the message must say what happened and what to do."""
import os, stat, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from fixwitness import dbtmode  # noqa: E402


def fake_dbt(tmp: Path, body: str) -> list[str]:
    script = tmp / "dbt"
    script.write_text("#!/bin/sh\n" + body)
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return [str(script)]


class DbtFailureMessages(unittest.TestCase):
    def test_deps_without_network_says_what_to_do_and_has_no_stack_trace(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            cmd = fake_dbt(tmp, 'echo "Traceback (most recent call last):" >&2\n'
                                'echo "  File \\"x.py\\", line 1, in index" >&2\n'
                                'echo "dbt_common.exceptions.connection.ConnectionError: HTTPSConnectionPool(host=\'hub.getdbt.com\'): '
                                'Max retries exceeded" >&2\nexit 2\n')
            with self.assertRaises(dbtmode.DbtError) as cm:
                dbtmode._run(cmd + ["deps"], tmp, dict(os.environ), 30)
            msg = str(cm.exception)
            self.assertIn("Run `dbt deps`", msg)
            self.assertNotIn("Traceback", msg)
            self.assertNotIn('File "x.py"', msg)

    def test_other_dbt_failures_drop_the_stack_trace_but_keep_the_last_line(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            cmd = fake_dbt(tmp, 'echo "Traceback (most recent call last):" >&2\n'
                                'echo "  File \\"x.py\\", line 1, in f" >&2\n'
                                'echo "ValueError: bad profile" >&2\nexit 2\n')
            with self.assertRaises(dbtmode.DbtError) as cm:
                dbtmode._run(cmd + ["compile"], tmp, dict(os.environ), 30)
            msg = str(cm.exception)
            self.assertIn("ValueError: bad profile", msg)
            self.assertNotIn('File "x.py"', msg)


if __name__ == "__main__":
    unittest.main()
