import tempfile
import textwrap
import unittest
from pathlib import Path

from fixwitness.equiv.callargs import bind, combine, frame_params, tables_for
from fixwitness.equiv.adapter import Table, Unrepresentable
from fixwitness.equiv.engine import verify_change

try:
    import pandas  # noqa: F401
except ImportError:
    pandas = None


def _fn_two_frames(end_df, start_df, n: int, key: str): ...
def _fn_dict(df, calibration: dict): ...


class CombineMixedShapeTests(unittest.TestCase):
    """The mixed-shape path compared repr() strings, so 0.0 vs -0.0 (equal in every engine) flagged."""

    def _mixed(self, a, b):
        # run 0 returns columns [x], run 1 returns columns [y]: shapes differ, so the repr fallback is used
        return combine([Table(["x"], [(a,)]), Table(["y"], [(b,)])])

    def test_signed_zero_equal(self):
        self.assertEqual(self._mixed(0.0, 1.0).rows, self._mixed(-0.0, 1.0).rows)

    def test_nan_and_none_equal(self):
        self.assertEqual(self._mixed(float("nan"), 1.0).rows, self._mixed(None, 1.0).rows)

    def test_real_difference_still_differs(self):
        self.assertNotEqual(self._mixed(0.0, 1.0).rows, self._mixed(0.5, 1.0).rows)
        self.assertNotEqual(self._mixed(0.0, 1.0).rows, self._mixed(0.0, 2.0).rows)


class CallArgsTests(unittest.TestCase):
    def test_frame_params_and_binding(self):
        import inspect
        src = "from __future__ import annotations\ndef f(end_df: pd.DataFrame, start_df: pd.DataFrame, n: int, key: str): ...\n"
        ns = {}
        exec(compile(src, "x", "exec"), ns)
        f = ns["f"]
        self.assertEqual(frame_params(f), ["end_df", "start_df"])
        t = Table(["a", "b"], [(1, 2), (3, 4), (5, 6)])
        ts = tables_for(f, [t])
        self.assertEqual(len(ts), 2)
        self.assertEqual(ts[1].rows, [(1, 2), (1, 2), (106, 6), (105, 4)])  # first key kept and duplicated, last and middle keys shifted (right-only / unmatched)
        kw = bind(f, ["F1", "F2"], {"a": "int", "b": "int"})
        self.assertEqual(kw, {"end_df": "F1", "start_df": "F2", "n": 2, "key": "a"})

    def test_dict_param_is_unrepresentable(self):
        ns = {}
        exec("from __future__ import annotations\ndef f(df, calibration: dict): ...\n", ns)
        with self.assertRaises(Unrepresentable):
            bind(ns["f"], ["F"], {"a": "int"})

    @unittest.skipUnless(pandas, "pandas needed")
    def test_multi_arg_function_is_checked(self):
        with tempfile.TemporaryDirectory() as d:
            body = """
                from __future__ import annotations
                import pandas as pd
                SCHEMA = {"a": "int", "b": "int"}
                def f(df: pd.DataFrame, factor: int) -> pd.DataFrame:
                    return df.assign(c=df["a"] * factor)
            """
            old = Path(d, "old.py"); old.write_text(textwrap.dedent(body))
            new = Path(d, "new.py"); new.write_text(textwrap.dedent(body).replace("* factor", "* factor + 0"))
            bad = Path(d, "bad.py"); bad.write_text(textwrap.dedent(body).replace("* factor", "* factor + 1"))
            self.assertEqual(verify_change(f"{new}:f", None, f"{old}:f")["status"], "PASS")
            self.assertEqual(verify_change(f"{bad}:f", None, f"{old}:f")["status"], "FAIL_DIVERGENCE")


if __name__ == "__main__":
    unittest.main()


def test_two_column_name_parameters_get_different_columns():
    from fixwitness.equiv import callargs

    def top_n(df: "pd.DataFrame", group_col: str, item_col: str):
        return df

    kw = callargs.bind(top_n, [object()], {"quantity": "int", "price": "float", "region": "str"})
    assert kw["group_col"] != kw["item_col"]
