"""Moving code between libraries: script files, steps no input can see, guessed column types and number spelling."""
import textwrap

import pytest

from fixwitness.equiv import partload
from fixwitness.equiv.repro import check_purity

SCRIPT = '''
import argparse
import os

parser = argparse.ArgumentParser()
args = parser.parse_args()
print("start {}".format(os.path.basename(__file__)))
table = open(args.path).read()
SEP = ";"


def join(parts, table):
    global SEP
    return SEP.join(parts) + str(len(table))


rows = open(table).read()
print(join([rows], table))

if __name__ == "__main__":
    os.remove(args.path)
'''


def test_a_function_of_a_script_is_loaded_without_the_script():
    part = partload.sliced(SCRIPT, "join")
    assert "parse_args" not in part and "open(" not in part and "remove" not in part
    assert check_purity(part, "join") is None


def test_a_line_that_fills_what_the_function_reads_is_kept():
    source = '''
TABLE = {}


def fill():
    TABLE["k"] = 1


def register(f):
    TABLE[f.__name__] = f
    return f


@register
def plug():
    pass


fill()


def f(x):
    return TABLE.get(x)


print(f(1))
'''
    part = partload.sliced(source, "f")
    assert "fill()" in part and "@register" in part and "print(" not in part


def test_writing_a_global_is_still_refused():
    assert check_purity("N = 0\ndef f(x):\n    global N\n    N += x\n    return N\n", "f") == "mutates global state"


# ---------------------------------------------------------------- with the libraries

def move(tmp_path, old: str, new: str, func: str = "f", **kwargs):
    pytest.importorskip("pandas")
    pytest.importorskip("polars")
    from fixwitness.equiv.engine import load_builtin_adapters, verify_change
    load_builtin_adapters()
    before, after = tmp_path / "before.py", tmp_path / "after.py"
    before.write_text("import pandas as pd\n" + textwrap.dedent(old), encoding="utf-8")
    after.write_text("import polars as pl\n" + textwrap.dedent(new), encoding="utf-8")
    return verify_change(f"{after}:{func}", before_path=str(before), **kwargs)


def test_a_change_of_container_alone_does_not_block_same(tmp_path):
    old = '''
        def f(values: pd.Series):
            return values.fillna(0.0).to_numpy(dtype=float) * 2
    '''
    new = '''
        def f(values: pl.Series):
            return values.fill_null(0.0).to_numpy() * 2
    '''
    result = move(tmp_path, old, new)
    assert result["verdict"] == "PASS", result.get("reason")


def test_results_that_are_always_empty_are_not_same(tmp_path):
    old = '''
        def f(df: pd.DataFrame, lookback: int = 10**6):
            return [df.iloc[t - lookback:t] for t in range(lookback, len(df) + 1)]
    '''
    new = '''
        def f(df: pl.DataFrame, lookback: int = 10**6):
            return [df.slice(t - lookback, lookback) for t in range(lookback, len(df) + 1)]
    '''
    result = move(tmp_path, old, new, schema="amount=int")
    assert result["verdict"] == "INCONCLUSIVE", result


def test_whole_numbers_and_last_digits_in_a_list_are_not_a_difference(tmp_path):
    old = '''
        def f(df: pd.DataFrame):
            return [{"a": v} for v in df["a"]]
    '''
    new = '''
        def f(df: pl.DataFrame):
            return [{"a": v} for v in df["a"]]
    '''
    result = move(tmp_path, old, new, schema="a=int")
    assert result["verdict"] == "PASS", result.get("reason")


def test_a_column_the_old_code_cannot_read_as_a_date_is_retried_as_text(tmp_path):
    old = '''
        def f(df: pd.DataFrame):
            return df[df["race_date"] >= "R1"]
    '''
    new = '''
        def f(df: pl.DataFrame):
            return df.filter(pl.col("race_date") >= "R1")
    '''
    result = move(tmp_path, old, new)
    assert result["verdict"] == "PASS", result.get("reason")


def test_new_code_that_breaks_on_real_dates_is_not_same(tmp_path):
    old = '''
        def f(df: pd.DataFrame, start: str):
            return df[df["race_date"] >= start]
    '''
    new = '''
        def f(df: pl.DataFrame, start: str):
            return df.filter(pl.col("race_date") >= start)
    '''
    assert move(tmp_path, old, new)["verdict"] != "PASS"


def test_columns_named_by_a_renaming_table_are_generated(tmp_path):
    old = '''
        NAMES = {"grade_code": "grade_num"}


        def f(df: pd.DataFrame):
            for source, target in NAMES.items():
                df[target] = df[source].fillna("").str.len() if source in df.columns else 0
            return df
    '''
    new = '''
        NAMES = {"grade_code": "grade_num"}


        def f(df: pl.DataFrame):
            return df.with_columns(pl.lit(0).alias(target) for source, target in NAMES.items())
    '''
    assert move(tmp_path, old, new)["verdict"] == "FAIL"


def test_parameters_without_annotations_are_typed_from_their_use(tmp_path):
    old = '''
        def f(df, group, start, lag=0):
            cut = start - lag
            return df[df[group] > cut]
    '''
    new = '''
        def f(df: pl.DataFrame, group, start, lag=0):
            cut = start - lag
            return df.filter(pl.col(group) > cut)
    '''
    result = move(tmp_path, old, new)
    assert result["verdict"] == "PASS", result.get("reason")
