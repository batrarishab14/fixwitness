"""numpy stack of `fixwitness upgrade`: the adapter's output encoding, and the dev cases on pinned versions."""
import io
import os
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from fixwitness import cli, upgradecheck
from fixwitness.equiv import Table, Unrepresentable
from fixwitness.equiv import numpy_adapter as na

try:
    import numpy as np
    HAVE_NUMPY = True
except ImportError:
    HAVE_NUMPY = False

DEV = Path(__file__).resolve().parents[1] / "benchmark" / "upgrade_dev"
NETWORK = bool(os.environ.get("FIXWITNESS_NETWORK_TESTS"))


class NumpyStackListed(unittest.TestCase):
    def test_numpy_is_a_stack(self):
        self.assertIn("numpy", upgradecheck.STACKS)

    def test_cli_accepts_numpy(self):
        with redirect_stdout(io.StringIO()):
            rc = cli.main(["upgrade", "numpy", "nope.py:f", "--from", "1.26.4", "--to", "2.2.6", "--json"])
        self.assertNotEqual(rc, 0)   # the file does not exist: an error, not a crash


@unittest.skipUnless(HAVE_NUMPY, "numpy needed")
class NumpyOutputEncoding(unittest.TestCase):
    def test_scalar_keeps_its_dtype(self):
        t = na.to_table(np.float32(2.5))
        self.assertEqual(t.columns, ["value", "dtype"])
        self.assertEqual(t.rows, [(2.5, "float32")])

    def test_array_one_row_per_element(self):
        t = na.to_table(np.array([1, 2], dtype="int64"))
        self.assertEqual(t.rows, [(1, "int64"), (2, "int64")])

    def test_dtype_change_alone_is_a_difference(self):
        from fixwitness.equiv import compare_tables
        a = na.to_table(np.array([3.0], dtype="float32"))
        b = na.to_table(np.array([3.0], dtype="float64"))
        self.assertTrue(compare_tables(a, b))

    def test_dict_result_gets_value_and_dtype_columns(self):
        t = na.to_table({"a": np.array([1.0]), "b": np.array([True])})
        self.assertEqual(t.columns, ["a", "a:dtype", "b", "b:dtype"])
        self.assertEqual(t.rows, [(1.0, "float64", True, "bool")])

    def test_dict_with_unequal_lengths_is_refused(self):
        with self.assertRaises(ValueError):
            na.to_table({"a": np.array([1.0]), "b": np.array([1.0, 2.0])})

    def test_none_in_int_column_becomes_nan(self):
        t = Table(["y"], [(1,), (None,)])
        cols = na._to_numpy_columns(t, {"y": "int"})
        self.assertEqual(cols["y"].dtype, np.float64)

    def test_unbuildable_input_is_unrepresentable(self):
        t = Table(["y"], [(2 ** 80,)])
        with self.assertRaises(Unrepresentable):
            na._to_numpy_columns(t, {"y": "int"})


@unittest.skipUnless(HAVE_NUMPY and NETWORK, "needs numpy and FIXWITNESS_NETWORK_TESTS=1 (installs pinned numpy)")
class NumpyDevCases(unittest.TestCase):
    """Dev-set cases on pinned numpy versions (tuned dev set; see benchmark/upgrade_dev/README.md)."""

    def _run(self, case, before, after, ordered=False):
        return upgradecheck.run_upgrade("numpy", str(DEV / case), before=before, after=after,
                                        schema="x=float,y=int", python="3.11", ordered=ordered)

    def test_c18_scalar_promotion_is_caught(self):
        self.assertEqual(self._run("nd_c18.py:f", "1.26.4", "2.2.6")["verdict"], "fail")

    def test_c19_array_scalar_promotion_is_caught(self):
        self.assertEqual(self._run("nd_c19.py:f", "1.26.4", "2.2.6")["verdict"], "fail")

    def test_k07_control_is_clean(self):
        self.assertEqual(self._run("nd_k07.py:f", "1.26.3", "1.26.4")["verdict"], "pass")

    def test_k08_control_is_clean(self):
        self.assertEqual(self._run("nd_k08.py:f", "1.26.3", "1.26.4")["verdict"], "pass")


@unittest.skipUnless(NETWORK, "needs FIXWITNESS_NETWORK_TESTS=1 (installs pandas 2.2.3 and 3.0.0)")
class PandasCopyOnWriteCase(unittest.TestCase):
    """The documented pandas-3 view pattern df["x"][mask] = v (tuned dev set; see benchmark/upgrade_dev/README.md)."""

    def test_view_pattern_is_caught(self):
        rec = upgradecheck.run_upgrade("pandas", str(DEV / "pd_c05_view.py:f"), before="2.2.3", after="3.0.0",
                                       schema="k=str,x=float,y=int", python=None)
        self.assertEqual(rec["verdict"], "fail")


if __name__ == "__main__":
    unittest.main()
