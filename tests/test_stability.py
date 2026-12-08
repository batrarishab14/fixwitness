"""Failures found by running the CLI on public dbt projects: the message must say what happened and what to do."""
import importlib.util, os, stat, sys, tempfile, unittest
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


NEEDS_SQL = unittest.skipUnless(importlib.util.find_spec("sqlglot") and importlib.util.find_spec("duckdb"),
                                "needs sqlglot and duckdb")


@NEEDS_SQL
class NoStackTraces(unittest.TestCase):
    """The CLI answers a bad path, an empty schema or a broken record in one line and exit code 2, not a stack trace."""

    def run_cli(self, *args):
        import subprocess
        d = tempfile.mkdtemp()
        Path(d, "a.sql").write_text("select 1")
        Path(d, "empty.sql").write_text("")
        Path(d, "s.sql").write_text("create table t (x int);")
        Path(d, "bad.json").write_text("{bad")
        env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")}
        env.pop("FIXWITNESS_TRACE", None)
        return subprocess.run([sys.executable, "-m", "fixwitness", *args], cwd=d, capture_output=True, text=True, env=env, timeout=60)

    def check(self, *args, says):
        p = self.run_cli(*args)
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertNotIn("Traceback", p.stderr)
        self.assertIn(says, p.stderr)

    def test_missing_file(self):
        self.check("sql-equiv", "nope.sql", "a.sql", "--schema", "s.sql", says="file not found: nope.sql")

    def test_empty_schema(self):
        self.check("sql-equiv", "a.sql", "a.sql", "--schema", "empty.sql", says="the schema names no table")

    def test_missing_replay_file(self):
        self.check("sql-equiv", "--replay", "nope.json", says="file not found")

    def test_broken_replay_file(self):
        self.check("sql-equiv", "--replay", "bad.json", says="JSON file could not be read")


@NEEDS_SQL
class SqlEquivErrorsSayWhy(unittest.TestCase):
    def test_both_queries_failing_shows_the_first_engine_error(self):
        from fixwitness import sqlequiv
        schema = sqlequiv.parse_schema("create table t (x integer);")
        rec = sqlequiv.check_equivalence("select y from t", "select y from t -- c", schema, None, None, 5, 1, False, None)
        self.assertEqual(rec["verdict"], "error")
        self.assertIn('"y"', rec["detail"])
        self.assertIn("--dialect", rec["detail"])


class GitMessages(unittest.TestCase):
    def run_in(self, d, *args):
        import subprocess
        env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")}
        return subprocess.run([sys.executable, "-m", "fixwitness", *args], cwd=d, capture_output=True, text=True, env=env, timeout=60)

    def test_repository_without_commits(self):
        import subprocess
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["git", "init", "-q", d], check=True)
            p = self.run_in(d, "check")
            self.assertEqual(p.returncode, 2)
            self.assertIn("no commits yet", p.stderr)
            self.assertIn("git commit", p.stderr)

    def test_unknown_base(self):
        import subprocess
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["git", "init", "-q", d], check=True)
            Path(d, "a.sql").write_text("select 1")
            subprocess.run(["git", "-C", d, "add", "."], check=True)
            subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"], check=True)
            p = self.run_in(d, "check", "--base", "nosuchbranch")
            self.assertEqual(p.returncode, 2)
            self.assertIn("nosuchbranch", p.stderr)
            self.assertIn("git branch -a", p.stderr)
