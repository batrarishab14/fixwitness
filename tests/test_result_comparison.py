"""A changed result must never compare equal to the old one because part of it was not read."""
import subprocess

import pytest

from fixwitness.checkedit import check_edit


def _status(tmp_path, old, new, function="f", schema=None):
    def git(*a):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True,
                       capture_output=True)

    (tmp_path / "m.py").write_text(old, encoding="utf-8")
    git("init", "-q")
    git("add", "m.py")
    git("commit", "-qm", "base")
    (tmp_path / "m.py").write_text(new, encoding="utf-8")
    return check_edit(f"{tmp_path / 'm.py'}:{function}", schema=schema, out_dir=None)["status"]


def _returns(expression, prelude=""):
    return f"{prelude}\n\ndef f(x: int):\n    return {expression}\n"


BOX = "class Box:\n    def __init__(self, v):\n        self.v = v\n"
SLOT = "class Slot:\n    __slots__ = ('v',)\n\n    def __init__(self, v):\n        self.v = v\n"


@pytest.mark.parametrize("old, new, prelude", [
    ("[[[[[[1]]]]]]", "[[[[[[2]]]]]]", ""),
    ("Box(Box(Box(1)))", "Box(Box(Box(2)))", BOX),
    ("Slot(1)", "Slot(2)", SLOT),
])
def test_a_change_deep_inside_a_result_is_found(tmp_path, old, new, prelude):
    assert _status(tmp_path, _returns(old, prelude), _returns(new, prelude)) == "DIFFERS"


@pytest.mark.parametrize("old, new", [
    ("(i for i in [1, 2])", "(i for i in [1, 3])"),
    ("lambda v: v", "lambda v: (v, v)[0]"),
])
def test_a_result_that_cannot_be_read_is_not_the_same(tmp_path, old, new):
    assert _status(tmp_path, _returns(old), _returns(new)) == "UNVERIFIED"


def test_returned_functions_are_told_apart_by_calling_them(tmp_path):
    pytest.importorskip("pandas")
    assert _status(tmp_path, _returns("lambda v: v + 1"), _returns("lambda v: v + 2")) == "DIFFERS"


def test_a_change_to_the_argument_is_found(tmp_path):
    code = "def f(x: list):\n    x.append({})\n    return 0\n"
    assert _status(tmp_path, code.format(1), code.format(2)) == "DIFFERS"


def test_equal_plain_results_still_match(tmp_path):
    assert _status(tmp_path, _returns("{'k': 1.0, 's': {1, 2}}"), _returns("{'k': 1.0, 's': {2, 1}}")) == "SAME"


@pytest.mark.parametrize("old, new", [
    ("pd.Series([1, 2])", "pd.Series([1, 99])"),
    ("pd.DataFrame({'a': [1, 2]})", "pd.DataFrame({'a': [1, 99]})"),
    ("pd.Series(['a'], dtype=pd.CategoricalDtype(['a', 'b']))",
     "pd.Series(['a'], dtype=pd.CategoricalDtype(['b', 'a']))"),
    ("pd.Series(['a'], dtype=pd.CategoricalDtype(['a', 'b']))",
     "pd.Series(['a'], dtype=pd.CategoricalDtype(['a', 'b'], ordered=True))"),
    ("pd.Series(['a'], dtype=pd.CategoricalDtype(['a', 'b']))",
     "pd.Series(['a'], dtype=pd.CategoricalDtype(['a', 'b', 'c']))"),
    ("pd.Series(['a'], dtype=pd.StringDtype('python'))", "pd.Series(['a'], dtype=pd.StringDtype('pyarrow'))"),
    ("pd.CategoricalDtype(['a', 'b'])", "pd.CategoricalDtype(['b', 'a'])"),
])
def test_a_changed_pandas_result_is_found(tmp_path, old, new):
    pytest.importorskip("pandas")
    pytest.importorskip("pyarrow")
    prelude = "import pandas as pd"
    assert _status(tmp_path, _returns(old, prelude), _returns(new, prelude)) == "DIFFERS"


def test_a_change_inside_a_long_array_is_found(tmp_path):
    pytest.importorskip("numpy")
    code = "import numpy as np\n\n\ndef f(x: int):\n    a = np.zeros(5000)\n    a[2500] = {}\n    return a\n"
    assert _status(tmp_path, code.format(1), code.format(2)) == "DIFFERS"


def test_a_dtype_that_has_been_used_equals_a_fresh_one():
    pd = pytest.importorskip("pandas")
    from fixwitness.equiv import fromtests, values

    used, fresh = pd.CategoricalDtype(["a", "b"]), pd.CategoricalDtype(["a", "b"])
    hash(used)
    assert fromtests.canon(used) == fromtests.canon(fresh)
    assert values.canon(used) == values.canon(fresh)
    assert values.describe(used) == values.describe(fresh)


def test_recorded_calls_tell_category_order_and_storage_apart():
    pd = pytest.importorskip("pandas")
    pytest.importorskip("pyarrow")
    from fixwitness.equiv import fromtests

    def column(dtype):
        return fromtests.canon(pd.Series(["a"], dtype=dtype))

    assert column(pd.CategoricalDtype(["a", "b"])) != column(pd.CategoricalDtype(["b", "a"]))
    assert column(pd.CategoricalDtype(["a", "b"])) != column(pd.CategoricalDtype(["a", "b"], ordered=True))
    assert column(pd.StringDtype("python")) != column(pd.StringDtype("pyarrow"))


def test_a_table_result_with_another_category_order_is_found(tmp_path):
    pytest.importorskip("pandas")
    code = ("import pandas as pd\n\nKINDS = pd.CategoricalDtype({})\n\n\n"
            "def f(df: pd.DataFrame):\n    return df.assign(c=df['a'].map(lambda v: 'a').astype(KINDS))\n")
    assert _status(tmp_path, code.format(["a", "b"]), code.format(["b", "a"]), schema="a=int") == "DIFFERS"
