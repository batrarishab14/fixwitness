"""Inputs learned from what a function asks for: a missing column, an unannotated argument named after its content."""
import textwrap

import pytest

pytest.importorskip("pandas")

from fixwitness.equiv.engine import load_builtin_adapters, verify_change


def check(tmp_path, code: str, old: str, new: str):
    load_builtin_adapters()
    before, after = tmp_path / "before.py", tmp_path / "after.py"
    before.write_text("import pandas as pd\n" + textwrap.dedent(code.format(old)), encoding="utf-8")
    after.write_text("import pandas as pd\n" + textwrap.dedent(code.format(new)), encoding="utf-8")
    return verify_change(f"{after}:f", before_path=str(before))


def test_column_the_code_asks_for_through_a_variable_is_added(tmp_path):
    code = '''
        NAME = "amount"

        def f(df):
            return df[NAME].sum() * {}
    '''
    assert check(tmp_path, code, "2", "3")["verdict"] == "FAIL"


def test_unannotated_window_argument_is_filled(tmp_path):
    code = '''
        def f(df, window):
            return df["price"].rolling(window).sum() * {}
    '''
    result = check(tmp_path, code, "2", "3")
    assert result["verdict"] == "FAIL"
    assert any("guessed from their names: window" in line for line in result["limits"])
