"""`file.py:Class.method` for scikit-learn style classes."""

import pytest

pytest.importorskip("pandas")

from fixwitness.equiv.engine import verify_change  # noqa: E402

CLS = """import pandas as pd


class AddFlags:
    def fit(self, X, y=None):
        self.variables_ = [c for c in X.columns if X[c].isna().any()]
        return self

    def transform(self, X):
        out = X.copy()
        for c in self.variables_:
            out[c + "_na"] = out[c].isna().astype({dtype!r})
        return out
"""


def _check(tmp_path, old, new, target="AddFlags.transform"):
    (tmp_path / "old.py").write_text(old)
    (tmp_path / "new.py").write_text(new)
    return verify_change(f"{tmp_path / 'new.py'}:{target}", before_path=str(tmp_path / "old.py"))


def test_method_is_fitted_and_run(tmp_path):
    res = _check(tmp_path, CLS.format(dtype="int64"), CLS.format(dtype="int64"))
    assert res["verdict"] == "PASS", res
    assert any("fitted it on each input" in x for x in res["limits"])


def test_dtype_change_is_seen_when_the_columns_vary_between_runs(tmp_path):
    res = _check(tmp_path, CLS.format(dtype="int64"), CLS.format(dtype="int8"))
    assert res["verdict"] == "FAIL", res


def test_constructor_that_needs_arguments_is_refused(tmp_path):
    src = "import pandas as pd\n\n\nclass A:\n    def __init__(self, k):\n        self.k = k\n\n    def transform(self, X):\n        return X\n"
    res = _check(tmp_path, src, src, "A.transform")
    assert res["verdict"] != "PASS" and "needs k" in str(res), res


SERIES = """import pandas as pd


class Scale:
    def _double(self, X: pd.Series, factor: float) -> pd.Series:
        out = pd.Series([0.0] * len(X){index})
        keep = X.notna()
        out[keep] = X[keep] * factor
        return out
"""


def test_series_method_is_given_columns_with_their_own_labels(tmp_path):
    res = _check(tmp_path, SERIES.format(index=""), SERIES.format(index=", index=X.index"), "Scale._double")
    assert res["verdict"] == "FAIL", res
