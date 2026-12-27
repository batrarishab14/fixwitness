"""Regression tests."""

import importlib.util
import tempfile
import unittest
from pathlib import Path

from fixwitness.equiv.engine import verify_change

HAVE_PANDAS = importlib.util.find_spec("pandas") is not None
HAVE_POLARS = importlib.util.find_spec("polars") is not None


def run(lib, schema, old, new):
    head = f"import {'pandas as pd' if lib == 'pandas' else 'polars as pl'}\nSCHEMA = {schema!r}\n"
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        for name, lines in (("old", old), ("new", new)):
            (d / f"{name}.py").write_text(head + "def f(df):\n" + "".join(f"    {x}\n" for x in lines), encoding="utf-8")
        return verify_change(str(d / "new.py") + ":f", before_path=str(d / "old.py") + ":f")


S = {"price": "float", "qty": "int"}
BIG = {"v": "float", "id": "int"}


class _Cases(unittest.TestCase):
    lib = "pandas"

    def differs(self, schema, old, new):
        res = run(self.lib, schema, old, new)
        self.assertEqual(res["verdict"], "FAIL", res.get("reason"))

    def never_different(self, schema, old, new):
        """Harmless, but no input can prove every changed part matters."""
        res = run(self.lib, schema, old, new)
        self.assertTrue(res["verdict"] == "PASS" or "cannot tell" in res.get("reason", ""), res)

    def same(self, schema, old, new):
        res = run(self.lib, schema, old, new)
        self.assertEqual(res["verdict"], "PASS", res.get("reason") or res.get("counterexample"))


@unittest.skipUnless(HAVE_PANDAS, "needs pandas")
class PandasObserved(_Cases):
    def test_in_place_function_that_returns_nothing(self):
        self.differs(S, ["df['qty'] += 1"], ["df['qty'] += 2"])
        self.same(S, ["df['qty'] += 1"], ["df['qty'] = df['qty'] + 1"])

    def test_dropped_copy_mutates_the_caller(self):
        self.differs(S, ["out = df.copy()", "out['qty'] = out['qty'].abs()", "return out['qty'].sum()"],
                     ["df['qty'] = df['qty'].abs()", "return df['qty'].sum()"])

    def test_function_with_nothing_to_compare_is_not_a_pass(self):
        self.assertEqual(run("pandas", S, ["x = df['qty'] + 1"], ["x = df['qty'] + 2"])["verdict"], "INCONCLUSIVE")

    def test_values_inside_a_returned_tuple(self):
        self.differs(S, ["return df.assign(t=df['price'] * 1.0825), 1"], ["return df.assign(t=df['price'] * 1.08250001), 1"])
        self.differs(S, ["return {'t': df['price']}"], ["return {'t': df['price'].astype('float32')}"])
        self.same(S, ["return df.assign(t=df['price'] * 3.0), 1"],
                  ["return df.assign(t=df['price'] + df['price'] + df['price']), 1"])

    def test_reproducer_is_not_written_for_a_difference_it_cannot_show(self):
        from fixwitness.equiv.repro import repro_py
        res = run("pandas", S, ["df['qty'] += 1"], ["df['qty'] += 2"])
        with self.assertRaises(ValueError):
            repro_py(res, "def f(df): pass", "def f(df): pass")

    def test_sizes_written_in_the_code(self):
        self.differs(BIG, ["return df['v'].rolling(30).mean()"], ["return df['v'].rolling(60).mean()"])
        self.differs(BIG, ["return df.head(50)"], ["return df.head(100)"])
        self.same(BIG, ["return df.head(50)"], ["return df.iloc[:50]"])

    def test_text_that_has_to_parse(self):
        schema = {"code": "str", "qty": "int"}
        self.differs(schema, ["return df.assign(v=df['code'].astype(int) * 2)"], ["return df.assign(v=df['code'].astype(int) * 3)"])

    def test_old_code_running_only_on_empty_or_null_inputs_is_not_a_pass(self):
        schema = {"code": "str", "qty": "int"}
        res = run("pandas", schema, ["return df['code'].map(lambda s: int(s.split('-')[1]) * 2)"],
                  ["return df['code'].map(lambda s: int(s.split('-')[1]) * 3)"])
        self.assertNotEqual(res["verdict"], "PASS")

    def test_time_zone_and_category_order(self):
        schema = {"ts": "timestamp", "qty": "int"}
        self.differs(schema, ["return df.assign(ts=df['ts'].dt.tz_convert('America/New_York'))"],
                     ["return df.assign(ts=df['ts'].dt.tz_convert('Europe/London'))"])
        k = {"k": "str"}
        self.differs(k, ["return df.assign(k=pd.Categorical(df['k'], categories=['a', 'A'], ordered=True))"],
                     ["return df.assign(k=pd.Categorical(df['k'], categories=['A', 'a'], ordered=True))"])


@unittest.skipUnless(HAVE_POLARS, "needs polars")
class PolarsObserved(_Cases):
    lib = "polars"

    def test_dtype_change_with_equal_values(self):
        self.differs(S, ["return df.select(pl.col('qty'))"], ["return df.select(pl.col('qty').cast(pl.Float64))"])

    def test_nan_is_not_null_in_polars(self):
        self.differs(S, ["return df.select('qty', 'price')"], ["return df.select('qty', pl.col('price').fill_nan(None))"])
        self.same(S, ["return df.select(pl.col('price').fill_nan(None))"],
                  ["return df.select(pl.when(pl.col('price').is_nan()).then(None).otherwise(pl.col('price')).alias('price'))"])

    def test_sort_by_direction(self):
        schema = {"id": "int", "v": "float"}
        self.differs(schema, ["return df.select(pl.col('id').sort_by('v'))"],
                     ["return df.select(pl.col('id').sort_by('v', descending=True))"])

    def test_sizes_and_containers(self):
        self.differs(BIG, ["return df.tail(30)"], ["return df.tail(45)"])
        self.differs(S, ["return df, 1"], ["return df.with_columns(pl.col('price') * 1.000000001), 1"])
        self.never_different(S, ["return {'n': df.height, 'd': df}"], ["return {'n': len(df), 'd': df.select('price', 'qty')}"])


if __name__ == "__main__":
    unittest.main()
