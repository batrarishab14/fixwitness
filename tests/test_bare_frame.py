import subprocess
import sys

import pytest

pytest.importorskip("pandas")

CODE = """import pandas as pd

SCHEMA = {"id": "int", "v": {"kind": "float", "not_null": True}}


def f(df: pd.DataFrame) -> pd.DataFrame:
    return df.dropna(subset=["v"])
"""


def test_declared_columns_are_never_missing(tmp_path):
    old, new = tmp_path / "old.py", tmp_path / "new.py"
    old.write_text(CODE)
    new.write_text(CODE.replace('df.dropna(subset=["v"])', "df"))
    run = subprocess.run([sys.executable, "-m", "fixwitness", "equiv", f"{new}:f", "--before", f"{old}:f"],
                         capture_output=True, text=True, cwd=tmp_path)
    assert run.stdout.startswith("PASS"), run.stdout + run.stderr
