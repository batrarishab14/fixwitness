"""A command that needs an optional package says which one to install instead of showing a stack trace."""
import subprocess
import sys

import pytest

CODE = "import sys; sys.modules['sqlglot'] = None; from fixwitness.cli import main; sys.exit(main(sys.argv[1:]))"


@pytest.mark.parametrize("argv", [["dbt-check"], ["dbt-check", "--help"], ["dbt-impact", "a", "b"], ["check-edits"]])
def test_command_names_the_missing_package(argv, tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "q.sql").write_text("select 1 as a\n")
    subprocess.run(["git", "add", "q.sql"], cwd=tmp_path, check=True)
    subprocess.run(["git", "-c", "user.name=me", "-c", "user.email=me@example.com", "commit", "-qm", "old"],
                   cwd=tmp_path, check=True)
    (tmp_path / "q.sql").write_text("select 2 as a\n")
    done = subprocess.run([sys.executable, "-c", CODE, *argv], cwd=tmp_path, capture_output=True, text=True)
    assert done.returncode == 2, done.stdout + done.stderr
    assert "pip install sqlglot" in done.stderr
    assert "Traceback" not in done.stderr
