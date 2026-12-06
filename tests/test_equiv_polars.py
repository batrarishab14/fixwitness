import tempfile
import textwrap
import unittest
from pathlib import Path

from fixwitness.equiv import adapters_for, driver
from fixwitness.equiv.proof import verify_digest

try:
    import polars  # noqa: F401
    from fixwitness.equiv import polars_adapter as pa
except ImportError:
    polars = None

S = {"id": "str", "x": "int", "y": "float"}


@unittest.skipUnless(polars, "polars needed")
class PolarsAdapterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, name, body):
        p = Path(self.tmp.name) / name
        p.write_text("import polars as pl\n" + textwrap.dedent(body))
        return str(p) + ":f"

    def test_registered_and_detected(self):
        f = self.write("a.py", "def f(df):\n    return df\n")
        self.assertTrue(any(a.name == "polars" for a in adapters_for(f)))

    def test_null_semantics_change_is_caught_with_minimal_input(self):
        a = self.write("a.py", 'def f(df):\n    return df.filter(pl.col("x") != 1)\n')
        b = self.write("b.py", 'def f(df):\n    return df.filter(pl.col("x").ne_missing(1))\n')
        r = driver.check(pa.PolarsAdapter(), a, b, S)
        self.assertEqual(r["proof"]["verdict"], "fail")
        self.assertTrue(verify_digest(r["proof"]))
        self.assertEqual(len(r["counterexample"]["rows"]), 1)

    def test_equivalent_refactor_passes(self):
        a = self.write("a.py", 'def f(df):\n    return df.group_by("id").agg(pl.col("x").sum())\n')
        b = self.write("b.py", 'def f(df):\n    return df.group_by("id", maintain_order=True).agg(pl.col("x").sum())\n')
        ad = pa.PolarsAdapter()
        self.assertEqual(driver.check(ad, a, b, S)["proof"]["verdict"], "pass")
        self.assertEqual(driver.check(ad, a, b, S, ordered=True)["proof"]["verdict"], "fail")

    def test_lazyframe_series_and_scalar_results(self):
        ad = pa.PolarsAdapter()
        lazy = self.write("l.py", 'def f(df):\n    return df.lazy().select(pl.col("x")).collect().lazy()\n')
        ser = self.write("s.py", 'def f(df):\n    return df["x"]\n')
        sca = self.write("c.py", 'def f(df):\n    return df["x"].sum()\n')
        for p in (lazy, ser, sca):
            self.assertEqual(driver.check(ad, p, p, S)["proof"]["verdict"], "pass")

    def test_schema_hint_and_guess(self):
        ad = pa.PolarsAdapter()
        f = self.write("h.py", 'SCHEMA = {"a": "float"}\ndef f(df):\n    return df\n')
        self.assertEqual(ad.infer_schema(ad.load(f, "after")), {"a": "float"})
        g = self.write("g.py", 'def f(df):\n    return df.group_by("customer_id").agg(pl.col("amount").sum())\n')
        self.assertEqual(ad.infer_schema(ad.load(g, "after")), {"customer_id": "str", "amount": "int"})


class SkipWithoutPolars(unittest.TestCase):
    def test_package_imports_without_polars(self):
        import importlib
        importlib.import_module("fixwitness.equiv.adapters")


if __name__ == "__main__":
    unittest.main()
