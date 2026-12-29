import subprocess
import sys

import pytest

pytest.importorskip("pandas")


def test_old_code_rejecting_a_guessed_type_is_not_a_difference(tmp_path):
    old, new = tmp_path / "old.py", tmp_path / "new.py"
    old.write_text("import pandas as pd\n\ndef top(df):\n    return df.nlargest(3, 'v')\n")
    new.write_text("import pandas as pd\n\ndef top(df):\n    return df.sort_values('v', ascending=False).head(3)\n")
    run = subprocess.run([sys.executable, "-m", "fixwitness", "equiv", f"{new}:top", "--before", f"{old}:top"],
                         capture_output=True, text=True, cwd=tmp_path)
    assert not run.stdout.startswith(("FAIL", "PASS")), run.stdout + run.stderr
