"""A "same" for two Python functions needs inputs that could have told them apart."""
import textwrap

import pytest

pytest.importorskip("pandas")

from fixwitness.equiv.engine import load_builtin_adapters, verify_change
from fixwitness.equiv.pandas_adapter import guess_schema


def check(tmp_path, old: str, new: str, func: str = "f"):
    load_builtin_adapters()
    before, after = tmp_path / "before.py", tmp_path / "after.py"
    before.write_text("import pandas as pd\n" + textwrap.dedent(old), encoding="utf-8")
    after.write_text("import pandas as pd\n" + textwrap.dedent(new), encoding="utf-8")
    return verify_change(f"{after}:{func}", before_path=str(before))


def test_kept_row_shows_in_a_column_the_code_never_names(tmp_path):
    code = '''
        def f(df):
            return df.drop_duplicates(subset=["customer_id"], keep="{}")
    '''
    assert check(tmp_path, code.format("first"), code.format("last"))["verdict"] == "FAIL"


def test_a_changed_line_no_input_can_tell_apart_is_not_same(tmp_path):
    code = '''
        def f(df):
            total = df["amount"].abs().sum()
            return total * {} if total > 10**40 else total
    '''
    result = check(tmp_path, code.format(2), code.format(3))
    assert result["verdict"] == "INCONCLUSIVE"
    assert "cannot tell" in result["reason"]


def test_a_rewrite_the_inputs_can_see_stays_same(tmp_path):
    old = '''
        def f(df):
            return (df["price"] * df["qty"]).sum()
    '''
    new = '''
        def f(df):
            total = df["price"] * df["qty"]
            return total.sum()
    '''
    assert check(tmp_path, old, new)["verdict"] == "PASS"


def test_named_aggregation_reads_the_source_column():
    schema = guess_schema('df.groupby("sensor_id").agg(jitter=("voltage", "std"))\n'
                          'pd.DataFrame(columns=["sensor_id", "jitter"])')
    assert "voltage" in schema and "jitter" not in schema


def test_method_given_fewer_columns_than_it_was_fitted_on(tmp_path):
    old = '''
        class Scale:
            def fit(self, X):
                self.columns = list(X.columns)
                return self

            def transform(self, X):
                return X[self.columns] * 2
    '''
    new = '''
        class Scale:
            def fit(self, X):
                self.columns = list(X.columns)
                return self

            def transform(self, X):
                return X[[c for c in self.columns if c in X.columns]] * 2
    '''
    result = check(tmp_path, old, new, "Scale.transform")
    assert result["verdict"] == "FAIL", result
