"""Regression tests."""
import contextlib
import io
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fixwitness import cli  # noqa: E402
from fixwitness.plan import PlanError, data_files_named, discover_sample  # noqa: E402
from fixwitness.report import visible_notes  # noqa: E402


def git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@e.invalid", *args], cwd=cwd, check=True,
                   capture_output=True)


def put(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text).lstrip())
    return path


def run_cli(*argv, cwd=None):
    out, old = io.StringIO(), os.getcwd()
    try:
        if cwd:
            os.chdir(cwd)
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = cli.main(list(argv))
    finally:
        os.chdir(old)
    return code, out.getvalue()


class FirstRunTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="fixwitness-first-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_literal_data_file_names(self):
        src = 'df = pd.read_csv("input/sales.csv")\nout.to_csv(\'output/summary.csv\')\nx = "not a file.txt"\n'
        self.assertEqual(data_files_named(src), ["input/sales.csv", "output/summary.csv"])

    def test_sample_named_by_the_script_is_found_outside_the_usual_folders(self):
        put(self.tmp / "etl/x.csv", "a\n1\n")  # a second candidate that is not the one named
        put(self.tmp / "weird/dir/sales.csv", "id,amount\n1,2\n")
        script = put(self.tmp / "jobs/job.py", 'import pandas as pd\npd.read_csv("weird/dir/sales.csv")\n')
        self.assertEqual(discover_sample(script.parent, [self.tmp], script), (self.tmp / "weird/dir/sales.csv").resolve())

    def test_input_folder_is_a_sample_folder(self):
        put(self.tmp / "input/sales.csv", "id,amount\n1,2\n")
        script = put(self.tmp / "jobs/job.py", "print(1)\n")
        self.assertEqual(discover_sample(script.parent, [self.tmp], script), (self.tmp / "input/sales.csv").resolve())

    def test_no_sample_says_where_it_looked(self):
        script = put(self.tmp / "jobs/job.py", "print(1)\n")
        with self.assertRaises(PlanError) as cm:
            discover_sample(script.parent, [self.tmp], script)
        self.assertIn("--sample", str(cm.exception))

    def test_script_with_fixed_paths_gets_a_hint_that_names_them(self):
        repo = self.tmp / "repo"
        put(repo / "input/sales.csv", "id,region,amount\n1,east,5\n2,west,6\n")
        put(repo / "jobs/summarize.py", """
            import csv
            rows = list(csv.DictReader(open("input/sales.csv")))
            csv.writer(open("output/summary.csv", "w")).writerows([[r["region"]] for r in rows])
            """)
        repo.mkdir(exist_ok=True)
        git(repo, "init", "-q")
        git(repo, "add", ".")
        git(repo, "commit", "-q", "-m", "x")
        (repo / "jobs/summarize.py").write_text((repo / "jobs/summarize.py").read_text() + "# changed\n")
        code, out = run_cli("check", cwd=repo)
        self.assertEqual(code, 1)
        first_row = next(l for l in out.splitlines() if l.startswith("| `jobs/summarize.py`"))
        self.assertIn("did not run on the sample", first_row)       # the table row says what happened
        self.assertIn("'input/sales.csv'", out)                      # and the detail names the fixed file
        self.assertIn("sys.argv[1]", out)
        self.assertIn("--run", out)

    def test_nothing_changed_says_what_to_do(self):
        repo = self.tmp / "repo"
        put(repo / "a.sql", "select 1 as x\n")
        git(repo, "init", "-q")
        git(repo, "add", ".")
        git(repo, "commit", "-q", "-m", "x")
        code, out = run_cli("check", cwd=repo)
        self.assertEqual(code, 0)
        self.assertIn("no file differs from HEAD", out)
        self.assertIn("--base main", out)

    def test_not_a_git_repo_gives_the_command_to_use(self):
        put(self.tmp / "a.sql", "select 1 as x\n")
        code, out = run_cli("check", cwd=self.tmp)
        self.assertEqual(code, 2)
        self.assertIn("--before old.sql --after new.sql", out)

    def test_bare_command_prints_usage_not_an_argparse_error(self):
        code, out = run_cli()
        self.assertEqual(code, 0)
        self.assertIn("fixwitness check", out)
        self.assertIn("fixwitness doctor", out)
        self.assertNotIn("required", out)

    def test_readme_quick_start_runs_as_written(self):
        """The commands of the README's Quick start (after the install) in a throwaway folder."""
        import re
        head = "\n".join((ROOT / "README.md").read_text(encoding="utf-8").splitlines()[:130])
        block = re.search(r"## Quick start.*?```bash\n(.*?)```", head, re.S)
        self.assertIsNotNone(block, "the quick start must be in the first 130 lines of the README")
        steps = [ln.split("  #")[0] for ln in block.group(1).splitlines()
                 if ln.strip() and not ln.startswith(("python3 -m venv", "pip install", "fixwitness demo"))]
        env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), FW_PYTHON=sys.executable)
        script = "set -e\nfixwitness() { \"$FW_PYTHON\" -m fixwitness \"$@\"; }\n" + "\n".join(steps) + "\n"
        done = subprocess.run(["bash", "-c", script], cwd=self.tmp, env=env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)  # check exits 1: the change fails
        self.assertIn("**FAIL**", done.stdout)
        self.assertIn("`n` changes from 3 to 2", done.stdout)

    @unittest.skipUnless(importlib.util.find_spec("sqlglot") and importlib.util.find_spec("duckdb"),
                         "the equivalence quickstart needs sqlglot and duckdb")
    def test_readme_equivalence_quick_start_runs_as_written(self):
        """The equivalence quickstart in the README: old vs new SQL differ (exit 1) and the proof replays."""
        import re
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        block = re.search(r"## Equivalence check: copy-paste quickstart.*?```bash\n(.*?)```", text, re.S)
        self.assertIsNotNone(block)
        steps = [ln for ln in block.group(1).splitlines()
                 if not ln.startswith(("python3 -m venv", "pip install"))]
        script = "fixwitness() { \"$FW_PYTHON\" -m fixwitness \"$@\"; }\n" + "\n".join(l.split("   #")[0] for l in steps) + "\n"
        env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), FW_PYTHON=sys.executable,
                   PATH=str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", ""))
        done = subprocess.run(["bash", "-c", script], cwd=self.tmp, env=env, capture_output=True, text=True)
        self.assertIn("DIFFERENT", done.stdout, done.stdout + done.stderr)
        self.assertIn("reproduces: different", done.stdout)

    @unittest.skipUnless(importlib.util.find_spec("sqlglot") and importlib.util.find_spec("duckdb"),
                         "the short demo needs sqlglot and duckdb")
    def test_demo_shows_the_silent_change_the_readme_shows(self):
        code, out = run_cli("demo")
        self.assertEqual(code, 0, out)
        self.assertIn("both versions return the same rows", out)
        self.assertIn("DIFFERENT - 1 rows vs 0 rows", out)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn(out.split("\nYour own dbt project")[0].rstrip(), readme)

    def test_visible_notes(self):
        proof = {"notes": ["SQL engine: sqlite (pip install duckdb to check with DuckDB's SQL)", "ran 10 of 99 cases",
                           "dbt: dbt-core and dbt-duckdb are not installed", "SQL dialect auto-detected: snowflake",
                           "the sample's tables did not join", "something ran 5 times"]}
        self.assertEqual([n.split(":")[0].split(" (")[0] for n in visible_notes(proof)],
                         ["SQL engine", "ran 10 of 99 cases", "dbt", "SQL dialect auto-detected"])


if __name__ == "__main__":
    unittest.main()
