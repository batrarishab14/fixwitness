"""Checks between pandas and Polars versions of a function that takes something other than one table."""
import inspect

import pytest

from fixwitness.equiv import moves
from fixwitness.equiv.engine import verify_change


def rows(candles, nodes, error: "np.ndarray", threshold, when: "pd.Timestamp", items: "list[dict]", df):
    frame = pd.DataFrame.from_records(candles)
    for node in nodes:
        node["parent"]
    if threshold > 0:
        return df.columns


def test_kinds_are_read_from_annotations_and_use():
    assert moves.read_shapes(rows) == {"candles": "records", "nodes": "records", "error": "array", "threshold": "float",
                                       "when": "timestamp", "items": "records"}


def test_a_table_parameter_has_no_kind():
    def f(df, data: "pd.DataFrame", table):
        return df["a"], data, table.groupby("a")
    assert moves.read_shapes(f) == {}


def test_dict_results_have_one_spelling():
    assert moves.result_text({"a": -0.0, "b": float("nan")}) == moves.result_text({"a": 0.0, "b": None})


def _run(tmp_path, old, new, func="f"):
    pytest.importorskip("pandas")
    pytest.importorskip("polars")
    (tmp_path / "old.py").write_text("import pandas as pd\nimport numpy as np\n" + old + "\n")
    (tmp_path / "new.py").write_text("import polars as pl\nimport numpy as np\n" + new + "\n")
    return verify_change(f"{tmp_path / 'new.py'}:{func}", None, f"{tmp_path / 'old.py'}:{func}", None, None, 3, False, None)


@pytest.mark.parametrize("old,new,changed", [
    ('def f(nodes):\n    return pd.DataFrame({"parent": [n["parent"] for n in nodes]})',
     'def f(nodes):\n    return pl.DataFrame({"parent": [n["parent"] for n in nodes]})',
     'def f(nodes):\n    return pl.DataFrame({"parent": [n["parent"] for n in nodes if n["parent"]]})'),
    ('def f(error: np.ndarray, weight: np.ndarray):\n    return pd.Series(error * weight).mean()',
     'def f(error: np.ndarray, weight: np.ndarray):\n    return pl.Series(values=error * weight, nan_to_null=True).mean()',
     'def f(error: np.ndarray, weight: np.ndarray):\n    return pl.Series(values=error * weight, nan_to_null=True).median()'),
    ('def f(df, threshold):\n    if threshold > 0:\n        return df[df["amount"] > threshold]\n    return df',
     'def f(df, threshold):\n    if threshold > 0:\n        return df.filter(pl.col("amount") > threshold)\n    return df',
     'def f(df, threshold):\n    return df.filter(pl.col("amount") >= threshold)'),
    ('def f(df):\n    return df.groupby("city", dropna=False)[["amount"]].sum()',
     'def f(df):\n    return df.group_by("city").agg(pl.col("amount").sum())',
     'def f(df):\n    return df.group_by("city").agg(pl.col("amount").max())'),
], ids=["records", "arrays", "scalar", "group keys"])
def test_a_faithful_move_passes_and_a_changed_one_fails(tmp_path, old, new, changed):
    assert _run(tmp_path, old, new)["status"] == "PASS"
    assert _run(tmp_path, old, changed)["status"] == "FAIL_DIVERGENCE"


def test_verify_takes_a_function_name(tmp_path, capsys):
    pytest.importorskip("pandas")
    pytest.importorskip("polars")
    from fixwitness.cli import main
    (tmp_path / "old.py").write_text('import pandas as pd\ndef _total(df):\n    return df["x"].sum()\ndef other(df):\n    return df\n')
    (tmp_path / "new.py").write_text('import polars as pl\ndef _total(df):\n    return df["x"].sum()\ndef other(df):\n    return df\n')
    code = main(["verify", f"{tmp_path / 'old.py'}:_total", f"{tmp_path / 'new.py'}:_total"])
    assert code == 0, capsys.readouterr().out


def test_a_renamed_argument_keeps_its_kind(tmp_path):
    res = _run(tmp_path, 'def f(series: pd.Series):\n    return len(series.dropna())',
               'def f(col: pl.Series):\n    return len(col.drop_nulls())')
    assert res["status"] == "PASS"


def test_a_type_error_on_guessed_columns_is_not_a_difference(tmp_path):
    res = _run(tmp_path, 'def f(df):\n    return df[["score"]]',
               'def f(df):\n    return df.select(pl.col("score").str.strip_chars())')
    assert res["verdict"] not in ("PASS", "FAIL")
    assert "--schema" in res["reason"]


FRAMES = 'def f(tree: list, loops: bool = False):\n    return pd.DataFrame([{"q": r} for r in tree])'


def test_the_same_frame_from_plain_values_is_not_a_difference(tmp_path):
    res = _run(tmp_path, FRAMES, 'def f(tree: list, loops: bool = False):\n    return pl.DataFrame([{"q": r} for r in tree])')
    assert res["status"] == "PASS"


def test_a_lost_row_from_plain_values_is_a_difference(tmp_path):
    res = _run(tmp_path, FRAMES, 'def f(tree: list, loops: bool = False):\n    return pl.DataFrame([{"q": r} for r in tree[1:]])')
    assert res["status"] == "FAIL_DIVERGENCE"


def test_two_failures_of_different_kinds_are_not_a_difference(tmp_path):
    res = _run(tmp_path, 'def f(ticks: list):\n    return ticks[0]', 'def f(ticks: list):\n    if not ticks:\n'
               '        raise ValueError("empty")\n    return ticks[0]')
    assert res["status"] == "PASS"


def test_a_column_the_guess_missed_is_added(tmp_path):
    body = ('def f(comments: {lib}.DataFrame, other: {lib}.DataFrame):\n    ids = set(other["cid"].{ids})\n    out = {{}}\n'
            '    for {row}:\n        if row["cid"] in ids:\n            out[str(row["cid"])] = row["comment-body"]\n    return out')
    res = _run(tmp_path, body.format(lib="pd", ids="values", row="_, row in comments.iterrows()"),
               body.format(lib="pl", ids="to_list()", row="row in comments.iter_rows(named=True)"))
    assert "KeyError" not in str(res)


@pytest.mark.parametrize("shift,verdict", [("1", "PASS"), ("2", "FAIL")])
def test_an_in_place_edit_alone_is_not_called_a_difference(tmp_path, shift, verdict):
    res = _run(tmp_path, 'def f(df):\n    df["y"] = df["x"] + 1\n    return df',
               f'def f(df):\n    return df.with_columns((pl.col("x") + {shift}).alias("y"))')
    assert res["verdict"] == verdict, res.get("reason")
    assert any("changes its argument df in place" in x for x in res["limits"])


def test_rounding_in_the_last_digit_does_not_pair_the_wrong_rows():
    from fixwitness.equiv.types import Table, compare_tables
    old, new = Table(["v"], [(200.0,), (20.0,)]), Table(["v"], [(199.99999999999997,), (20.0,)])
    assert compare_tables(old, new) == []


def test_an_old_file_without_a_pandas_import_still_runs_on_pandas(tmp_path):
    pytest.importorskip("pandas")
    pytest.importorskip("polars")
    (tmp_path / "old.py").write_text('def f(df):\n    return df.where(df["x"] > 0)\n')
    (tmp_path / "new.py").write_text('import polars as pl\ndef f(df):\n    return df.filter(pl.col("x") > 0)\n')
    res = verify_change(f"{tmp_path / 'new.py'}:f", None, f"{tmp_path / 'old.py'}:f", None, None, 3, False, None)
    assert res["adapter"] == "pandas->polars", res.get("reason")
