"""Unit tests for the automatic-input generator (fixwitness upgrade pandas --auto). No environments are built."""
import ast
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest

from fixwitness import autoinput as A
import importlib.util as _ilu

HAVE_NP_PD = bool(_ilu.find_spec("numpy") and _ilu.find_spec("pandas"))
needs_np_pd = unittest.skipUnless(HAVE_NP_PD, "needs numpy and pandas")


def rewrite(src):
    tree = ast.parse(textwrap.dedent(src))
    fx = A.Fixer()
    fx.visit(tree)
    ast.fix_missing_locations(tree)
    return ast.unparse(tree), fx.count


class FixerTest(unittest.TestCase):
    def test_inplace_becomes_assignment(self):
        out, n = rewrite("def f(df):\n    df['a'].fillna(0, inplace=True)\n    return df\n")
        self.assertEqual(n, 1)
        self.assertIn("df['a'] = df['a'].fillna(0)", out)
        compile(out, "x", "exec")

    def test_chained_assignment_becomes_loc(self):
        out, n = rewrite("def f(df, i):\n    df['c'][i] = 1\n")
        self.assertEqual(n, 1)
        self.assertIn("df.loc[i, 'c'] = 1", out)

    def test_masked_chained_assignment(self):
        out, _ = rewrite("def f(df):\n    df[df['c'] < 0]['c'] = 0\n")
        self.assertIn("df.loc[df['c'] < 0, 'c'] = 0", out)

    def test_epoch_cast_gets_ns_unit(self):
        out, n = rewrite("def f(ix):\n    return ix.astype('int64') // 10**9\n")
        self.assertEqual(n, 1)
        self.assertIn("datetime64[ns]", out)

    def test_plain_code_untouched(self):
        out, n = rewrite("def f(df):\n    return df['a'] + 1\n")
        self.assertEqual(n, 0)


class NewInputFamiliesTest(unittest.TestCase):
    def test_is_object_dtype_also_true_for_str(self):
        out, n = rewrite("def f(df):\n    if is_object_dtype(df.columns):\n        return 1\n")
        self.assertEqual(n, 1)
        self.assertIn("is_object_dtype(_v) or str(getattr(_v, 'dtype', _v)) == 'str'", out)
        compile(out, "x", "exec")

    def test_table_returned_by_a_method_on_self(self):
        tree = ast.parse(textwrap.dedent("""
            def f(self):
                t = self.ranker.get_ranks('')
                a = t[self.category_name]
                b = t[self.other_names].sum(axis=1)
                if self.neutral_names:
                    c = t[self.neutral_names].sum(axis=1)
        """))
        stubs, cols = A.table_stubs(tree)
        self.assertEqual(stubs, [("ranker", "get_ranks")])
        self.assertEqual(cols["category_name"], {"many": False, "optional": False})
        self.assertEqual(cols["other_names"], {"many": True, "optional": False})
        self.assertEqual(cols["neutral_names"], {"many": True, "optional": True})

    def test_no_stub_without_a_named_column(self):
        tree = ast.parse("def f(self):\n    t = self.db.query('x')\n    return t['a']\n")
        self.assertEqual(A.table_stubs(tree), ([], {}))

    def test_dtype_name_is_not_learned_as_a_column(self):
        self.assertEqual(A.learn_columns(TypeError("Invalid column value for dtype 'str'"), []), [])


class MemoryAddressTest(unittest.TestCase):
    def test_object_ids_are_not_compared(self):
        import types
        try:
            import numpy, pandas
        except ImportError:
            self.skipTest("pandas not installed")
        A.np, A.pd = numpy, pandas
        o = types.SimpleNamespace(name="a", _plot_id=140737353888768, user_id=7)
        self.assertEqual(A.canon(o), {"name": "a"})


    def test_pandas_text_arrays_compare_by_value(self):
        try:
            import numpy, pandas
        except ImportError:
            self.skipTest("pandas not installed")
        A.np, A.pd = numpy, pandas
        self.assertEqual(A.canon(pandas.array(["a", "b"], dtype="string")), ["a", "b"])


class LearnColumnsTest(unittest.TestCase):
    def test_bare_keyerror(self):
        self.assertEqual(A.learn_columns(KeyError("price"), []), ["price"])

    def test_list_keyerror(self):
        e = KeyError("None of [Index(['case:concept:name', 'time:timestamp'], dtype='object')] are in the [columns]")
        self.assertEqual(A.learn_columns(e, []), ["case:concept:name", "time:timestamp"])

    def test_missing_columns_message(self):
        e = ValueError("dataframe annotations misses the following required columns: range_onset,range_offset")
        self.assertEqual(A.learn_columns(e, []), ["range_onset", "range_offset"])

    def test_unrelated_error_learns_nothing(self):
        self.assertEqual(A.learn_columns(TypeError("bad operand"), []), [])


class RiskyLinesTest(unittest.TestCase):
    def test_finds_each_pattern(self):
        src = "def f(df, i):\n    df['a'].fillna(0, inplace=True)\n    df['b'][i] = 2\n    return df.index.astype('int64')\n"
        self.assertEqual(A.risky_lines(src), [2, 3, 4])

    def test_clean_code(self):
        self.assertEqual(A.risky_lines("def f(df):\n    return df.sum()\n"), [])


class EpochDetectTest(unittest.TestCase):
    def test_patterns(self):
        for s in ("x.astype('int64') // 10**9", "x.values.astype(np.int64) / 1e9", "y // 1_000_000_000"):
            self.assertTrue(A.EPOCH_RE.search(s), s)
        self.assertFalse(A.EPOCH_RE.search("x.astype('float64')"))


@unittest.skipUnless(__import__("importlib").util.find_spec("pandas"), "pandas not installed")
class WorkerTest(unittest.TestCase):
    """The worker on a local module in the current environment: inputs come only from the function's code."""

    def run_worker(self, code, fn, fix=False):
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "fwauto_case.py"), "w") as f:
            f.write(textwrap.dedent(code))
        tf, of = os.path.join(d, "t.json"), os.path.join(d, "o.json")
        json.dump({"id": fn, "mod": "fwauto_case", "fn": fn}, open(tf, "w"))
        src = os.path.join(os.path.dirname(A.__file__), "..")
        env = dict(os.environ, PYTHONPATH=os.pathsep.join([d, os.path.abspath(src)]))
        subprocess.run([sys.executable, "-m", "fixwitness.autoinput", tf, of] + (["--fix"] if fix else []),
                       check=True, env=env, cwd=d, capture_output=True)
        return json.load(open(of))

    def test_callable_keyword_only_and_object_parameters(self):
        r = self.run_worker("""
            import random
            def f(df, transform, settings, *, scale):
                return transform(df["v"] * scale * settings.weight + settings.shift) + random.random() * 0
        """, "f")
        ok = [v for v in r["variants"] if v["status"] == "ok"]
        self.assertTrue(ok, r["variants"][:1])
        self.assertFalse(any(v.get("unstable") for v in ok))

    def test_unseeded_randomness_is_unstable(self):
        r = self.run_worker("""
            import numpy as np
            def f(df):
                return df["v"] + np.random.default_rng().random()
        """, "f")
        ok = [v for v in r["variants"] if v["status"] == "ok"]
        self.assertTrue(ok and all(v.get("unstable") for v in ok))

    def test_columns_and_learned_columns(self):
        r = self.run_worker("""
            KEY = "amount"
            def f(df):
                return df[KEY].sum() + df["fee"].sum() + df["late"].sum()
        """, "f")
        self.assertEqual(r["status"], "ran")
        ok = [v for v in r["variants"] if v["status"] == "ok"]
        self.assertTrue(ok)
        self.assertIn("amount", r["read_from_code"]["columns"])

    def test_risky_line_reported(self):
        r = self.run_worker("""
            def f(df):
                df["v"].fillna(0, inplace=True)
                return df
        """, "f")
        self.assertEqual(len(r["risky_lines"]), 1)

    def test_fix_run_reports_diff(self):
        r = self.run_worker("""
            def f(df):
                df["v"].fillna(0, inplace=True)
                return df
        """, "f", fix=True)
        self.assertEqual(r["fix_rewrites"], 1)
        self.assertIn("fillna(0)", r["fix_diff"])


class CompareTest(unittest.TestCase):
    def test_differ_and_one_side(self):
        o = {"status": "ran", "variants": [{"status": "ok", "out": [1]}, {"status": "ok", "out": [2]}, {"status": "error"}]}
        n = {"status": "ran", "variants": [{"status": "ok", "out": [1]}, {"status": "ok", "out": [3]}, {"status": "ok", "out": [0]}]}
        c = A.compare_sides(o, n)
        self.assertEqual(c["differ"], [1])
        self.assertEqual(len(c["one_side"]), 1)

    def test_not_run(self):
        c = A.compare_sides({"status": "not_run", "reason": "x"}, {"status": "ran", "variants": []})
        self.assertEqual(c["verdict"], "error")


if __name__ == "__main__":
    unittest.main()


class SqlMechanismsTest(unittest.TestCase):
    def test_regex_example_matches_in_full(self):
        import re
        from fixwitness.sqlequiv import regex_example
        for p in (r"\d", r"^(?:GPO-)?CHRG-(\d+)([a-z]+)(\d.*)", r"[^0-9]", r"^[A-Z]\d{2}(\.\d+)?$", r"(foo)+bar"):
            ex = regex_example(p)
            self.assertIsNotNone(ex, p)
            self.assertTrue(re.fullmatch(p, ex), (p, ex))
        self.assertIsNone(regex_example("(unclosed"))

    @unittest.skipUnless(__import__("importlib").util.find_spec("sqlglot"), "sqlglot not installed")
    def test_numeric_cast_columns(self):
        from fixwitness.upgradecheck import numeric_cast_columns, _numeric_text
        sql = "SELECT REGEXP_REPLACE(h.congress::VARCHAR, '[^0-9]', '')::INTEGER, TRY_CAST(z AS INT), CAST(p AS TEXT) FROM h"
        self.assertEqual(numeric_cast_columns(sql, "duckdb"), {"congress"})
        t = _numeric_text({"h": [{"congress": "abc", "x": "abc"}, {"congress": "12", "x": None}]},
                          {"h": {"congress": "text", "x": "text"}}, {"congress"})
        self.assertEqual(t["h"][0], {"congress": "3", "x": "abc"})
        self.assertEqual(t["h"][1]["congress"], "12")


@unittest.skipUnless(__import__("importlib").util.find_spec("pandas"), "pandas not installed")
class TextRoundTripTest(unittest.TestCase):
    def test_datetimes_reparsed_others_kept(self):
        import pandas as pd
        A.pd = pd
        df = pd.DataFrame({"t": pd.to_datetime(["2026-01-05 09:00:00"]), "x": [1.5]})
        out = A._from_text([df, {"s": df["t"]}, 3])
        self.assertTrue(str(out[0]["t"].dtype).startswith("datetime64"))
        self.assertEqual(out[0]["t"].iloc[0], df["t"].iloc[0])
        self.assertEqual(out[0]["x"].iloc[0], 1.5)
        self.assertEqual(out[2], 3)


class DtypeObjectTest(unittest.TestCase):
    def test_dtype_object_branch_is_risky_and_rewritten(self):
        src = "def f(s):\n    if str(s.dtype) != 'object':\n        return s\n    return s.str.lower()\n"
        self.assertEqual(A.risky_lines(src), [2])
        out, n = rewrite(src)
        self.assertEqual(n, 1)
        self.assertIn("not in ('object', 'O', 'str')", out)

    def test_attribute_error_learns_column(self):
        e = AttributeError("'DataFrame' object has no attribute 'source'")
        self.assertEqual(A.learn_columns(e, []), ["source"])

    def test_value_sets_from_module_constants(self):
        import types
        m = types.ModuleType("fw_vs")
        exec("TRUE = frozenset(('true', 'yes'))\nN = 3\ndef g(x):\n    return x in TRUE\n", m.__dict__)
        import linecache, sys as _s
        src = "TRUE = frozenset(('true', 'yes'))\nN = 3\ndef g(x):\n    return x in TRUE\n"
        f = tempfile.NamedTemporaryFile("w", suffix=".py", delete=False); f.write(src); f.close()
        spec = __import__("importlib.util").util.spec_from_file_location("fw_vs", f.name)
        mod = __import__("importlib.util").util.module_from_spec(spec); spec.loader.exec_module(mod)
        self.assertEqual(A.value_sets([mod.g]), [["true", "yes"]])


class TestUnstableOutput(unittest.TestCase):
    def test_unstable_variant_is_not_compared(self):
        from fixwitness.autoinput import compare_sides
        o = {"status": "ran", "variants": [{"status": "ok", "out": [1], "unstable": True}, {"status": "ok", "out": [2]}]}
        n = {"status": "ran", "variants": [{"status": "ok", "out": [9]}, {"status": "ok", "out": [2]}]}
        c = compare_sides(o, n)
        self.assertEqual(c["differ"], [])
        self.assertEqual(c["unstable"], [0])
        self.assertEqual(c["ran_both"], 1)


class PolarsNumpyStackTest(unittest.TestCase):
    """Polars 2 and NumPy 2 support: pure checks that need neither library version installed."""

    def setUp(self):
        self._stack = A.STACK

    def tearDown(self):
        A.STACK = self._stack

    def fix(self, code):
        tree = ast.parse(textwrap.dedent(code))
        fx = A.Fixer()
        fx.visit(tree)
        return fx.count, ast.unparse(tree)

    def test_polars_rewrites_explode_and_collect(self):
        A.STACK = "polars"
        n, out = self.fix("""
            def f(df, lf):
                return df.explode("tags"), lf.join(df.lazy(), on="id", how="left").collect()
        """)
        self.assertEqual(n, 2)
        self.assertIn("explode('tags', empty_as_null=True)", out)
        self.assertIn("collect(engine='in-memory')", out)

    def test_polars_leaves_explicit_choices_and_pandas_patterns(self):
        A.STACK = "polars"
        n, out = self.fix("""
            def f(df, lf):
                df["v"].fillna(0, inplace=True)
                return df.explode("t", empty_as_null=False), lf.collect(engine="streaming")
        """)
        self.assertEqual(n, 0)

    def test_numpy_has_no_rewrite_but_flags_small_types(self):
        A.STACK = "numpy"
        n, _ = self.fix("def f(img):\n    return img.astype('int64')\n")
        self.assertEqual(n, 0)
        lines = A.risky_lines("def f(img):\n    img = img.astype(np.uint8)\n    return img + 10\n")
        self.assertEqual(lines, [3])

    def test_polars_risky_lines(self):
        A.STACK = "polars"
        src = "def f(a, b):\n    x = a.join(b, on='k').collect()\n    return x.explode('t')\n"
        self.assertEqual(A.risky_lines(src), [2, 3])

    def test_order_only(self):
        a = {"cols": ["k"], "index": [0, 1], "rows": [[1], [2]]}
        b = {"cols": ["k"], "index": [0, 1], "rows": [[2], [1]]}
        self.assertTrue(A._order_only(a, b))
        self.assertFalse(A._order_only(a, {"cols": ["k"], "index": [0, 1], "rows": [[2], [3]]}))
        big = {"cols": ["k"], "n": 9, "ordered": "x", "sorted": "s"}
        self.assertTrue(A._order_only(big, dict(big, ordered="y")))

    def test_compare_polars_order_only_and_new_side_unstable(self):
        r = lambda rows, **k: dict({"status": "ok", "out": {"cols": ["k"], "index": [0, 1], "rows": rows}}, **k)
        o = {"status": "ran", "variants": [r([[1], [2]]), r([[1], [2]])]}
        n = {"status": "ran", "variants": [r([[2], [1]]), r([[2], [1]], unstable=True)]}
        c = A.compare_sides(o, n, "polars")
        self.assertEqual(c["differ"], [0, 1])
        self.assertEqual(c["order_only"], [0, 1])
        self.assertEqual(A.compare_sides(o, n, "pandas")["order_only"], [])

    def test_compare_dtype_only_for_numpy(self):
        v = lambda dt: {"status": "ok", "out": [1.0], "dtypes": dt}
        o = {"status": "ran", "variants": [v("float64")]}
        n = {"status": "ran", "variants": [v("float32")]}
        self.assertEqual(A.compare_sides(o, n, "numpy")["dtype_only"], [0])
        self.assertEqual(A.compare_sides(o, n, "pandas")["dtype_only"], [])

    @needs_np_pd
    def test_numpy_arrays_reach_the_type_maximum(self):
        import numpy as np
        import pandas as pd
        A.np, A.pd = np, pd   # the worker sets these when it starts
        a = A._np_array(list(range(40)), 1)
        self.assertEqual(str(a.dtype), "uint8")
        self.assertEqual(int(a.max()), 255)
        self.assertEqual(str(A._np_array([1.5, 2.5], 3).dtype), "float32")


class ToolMistakesTest(unittest.TestCase):
    """Two false FAILs from the round-2 hunt (holoviews, transbigdata)."""

    def test_type_name_in_error_is_not_a_column(self):
        self.assertEqual(A.learn_columns(KeyError("str"), []), [])

    def test_versions_that_learned_different_columns_are_not_compared(self):
        o = {"status": "ran", "variants": [{"status": "ok", "out": [1], "learned_columns": []}]}
        n = {"status": "ran", "variants": [{"status": "ok", "out": [2], "learned_columns": ["str"]}]}
        c = A.compare_sides(o, n)
        self.assertEqual(c["differ"], [])
        self.assertEqual(c["input_mismatch"], [0])

    @needs_np_pd
    def test_memory_addresses_and_object_ids_are_ignored(self):
        import numpy as np
        import pandas as pd
        A.np, A.pd = np, pd
        class E: pass
        e = E(); e.id = 140234567890123; e.label = "x <obj at 0x7f3a2b1c9d40>"
        self.assertEqual(A.canon(e), {"label": "x <obj at 0x?>"})


class TwoDimensionalArrayTest(unittest.TestCase):
    @needs_np_pd
    def test_tuple_subscript_makes_a_2d_array(self):
        import numpy as np
        import pandas as pd
        A.np, A.pd = np, pd
        old = A.STACK
        try:
            A.STACK = "numpy"
            A.analyse_src = None
            A.PARAM_USES.clear(); A.PARAM_USES["x"] = {"sub", "sub2d"}
            A.NUMS_SEEN[:] = [60, 64]
            a = A.stack_convert("x", pd.Series([1.0, 2.0]), 1)
            self.assertEqual(a.shape, (4, 65))
            self.assertEqual(str(a.dtype), "uint8")
        finally:
            A.STACK = old
            A.PARAM_USES.clear()


class OpaqueObjectTest(unittest.TestCase):
    @needs_np_pd
    def test_array_like_compared_by_values_and_empty_objects_by_type(self):
        import numpy as np
        import pandas as pd
        A.np, A.pd = np, pd
        class Arr:
            def to_numpy(self):
                return np.array([1, 2])
        class Empty:
            pass
        self.assertEqual(A.canon(Arr()), {"type": "Arr", "values": [1, 2]})
        self.assertEqual(A.canon(Empty()), "'Empty'")


class PathNoiseTest(unittest.TestCase):
    @needs_np_pd
    def test_install_and_temp_folders_are_not_results(self):
        import tempfile as _t
        import numpy as np
        import pandas as pd
        A.np, A.pd = np, pd
        old = list(A.ENV_ROOTS)
        A.ENV_ROOTS[:] = ["/opt/envs/abc123"]
        try:
            self.assertEqual(A.canon("/opt/envs/abc123/lib/x/data.json"), "<env>/lib/x/data.json")
        finally:
            A.ENV_ROOTS[:] = old
        self.assertEqual(A.canon(_t.gettempdir() + "/tmpab12cd/out.csv"), "<tmp>/out.csv")
