import tempfile
import textwrap
import unittest
from pathlib import Path

from fixwitness.equiv import adapters_for, driver
from fixwitness.equiv import pandas_adapter as pa
from fixwitness.equiv.proof import verify_digest

S = {"datetime": "timestamp", "group": "str", "value": "int"}


try:
    import pandas  # noqa: F401
except ImportError:
    pandas = None


@unittest.skipUnless(pandas, "pandas needed")
class PandasAdapterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, name, body):
        p = Path(self.tmp.name) / name
        p.write_text("import pandas as pd\n" + textwrap.dedent(body))
        return str(p)

    def test_registered_and_detected(self):
        f = self.write("a.py", "def f(df):\n    return df\n")
        self.assertTrue(any(a.name == "pandas" for a in adapters_for(f + ":f")))

    def test_label_dependent_function_is_caught_with_two_rows(self):
        f = self.write("bad.py", """
            def f(df):
                v = df["value"].to_numpy()
                return pd.DataFrame({"own": v, "picked": [v[i] for i in df.index]})
        """)
        r = driver.check(pa.PandasAdapter(perturb_after="reversed"), f + ":f", f + ":f", S)
        self.assertEqual(r["proof"]["verdict"], "fail")
        self.assertTrue(verify_digest(r["proof"]))
        self.assertLessEqual(len(r["counterexample"]["rows"]), 2)

    def test_label_independent_function_never_flagged(self):
        f = self.write("ok.py", """
            def f(df):
                return df.groupby("group")["value"].sum().reset_index()
        """)
        for mode in pa.INDEX_MODES[1:]:
            with self.subTest(mode=mode):
                r = driver.check(pa.PandasAdapter(perturb_after=mode), f + ":f", f + ":f", S)
                self.assertEqual(r["proof"]["verdict"], "pass")

    def test_before_after_difference_and_equivalent_refactor(self):
        a = self.write("a.py", 'def f(df):\n    return df.groupby("group")["value"].sum().reset_index()\n')
        b = self.write("b.py", 'def f(df):\n    return df.groupby("group", as_index=False).agg(value=("value", "sum"))\n')
        c = self.write("c.py", 'def f(df):\n    return df.groupby("group")["value"].max().reset_index()\n')
        ad = pa.PandasAdapter()
        self.assertEqual(driver.check(ad, a + ":f", b + ":f", S)["proof"]["verdict"], "pass")
        r = driver.check(ad, a + ":f", c + ":f", S)
        self.assertEqual(r["proof"]["verdict"], "fail")
        self.assertLessEqual(len(r["counterexample"]["rows"]), 2)

    def test_gh59350_repro_does_not_crash_the_checker(self):
        # the verdict depends on the installed pandas; a fixed pandas passes
        p = str(Path(__file__).resolve().parent.parent / "benchmark/pandas_adapter/gh59350.py") + ":resample_sum"
        r = driver.check(pa.PandasAdapter(perturb_after="reversed"), p, p, S)
        self.assertIn(r["proof"]["verdict"], ("pass", "fail"))

    def test_single_function_file_and_inferred_schema(self):
        f = self.write("one.py", """
            def revenue(df):
                return df.groupby("customer_id")["amount"].sum().reset_index()
        """)
        ad = pa.PandasAdapter()
        art = ad.load(f, "after")
        self.assertEqual(ad.infer_schema(art), {"customer_id": "str", "amount": "int"})

    def test_module_schema_wins_and_two_functions_need_a_name(self):
        f = self.write("s.py", 'SCHEMA = {"a": "float"}\ndef f(df):\n    return df\n')
        ad = pa.PandasAdapter()
        self.assertEqual(ad.infer_schema(ad.load(f, "after")), {"a": "float"})
        g = self.write("two.py", "def f(df):\n    return df\ndef g(df):\n    return df\n")
        with self.assertRaises(ValueError):
            ad.load(g, "after")

    def test_built_in_package_registers_adapter(self):
        import importlib
        mod = importlib.import_module("fixwitness.equiv.adapters")
        self.assertTrue(hasattr(mod, "pandas_adapter"))


if __name__ == "__main__":
    unittest.main()
