"""Regression tests."""
import tempfile
import textwrap
import unittest
from pathlib import Path

from fixwitness.equiv import callargs
from fixwitness.equiv.engine import replay_record, verify_change

try:
    import pandas  # noqa: F401
except ImportError:
    pandas = None


class _Files(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, name, body):
        p = Path(self.tmp.name) / name
        p.write_text("import pandas as pd\n" + textwrap.dedent(body))
        return str(p)

    def check(self, before, after, fn, planner=True, schema=None):
        b, a = self.write("before.py", before), self.write("after.py", after)
        return verify_change(f"{a}:{fn}", None, f"{b}:{fn}", schema, None, 3, False, None, planner=planner)


class FrameSchemaInference(unittest.TestCase):
    def test_b_merge_keys_and_post_merge_columns(self):
        d = tempfile.mkdtemp()
        p = Path(d) / "m.py"
        p.write_text('from __future__ import annotations\ndef f(orders: pd.DataFrame, carriers: pd.DataFrame):\n    m = orders.merge(carriers, on="carrier_id")\n    return m[m["weight"] > 5]\n')
        import importlib.util
        spec = importlib.util.spec_from_file_location("m_b", p)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        flat = {"carrier_id": "int", "weight": "float", "name": "str"}
        got = callargs.infer_frame_schemas(mod.f, flat)
        # `weight` is read only after the merge: with no probe it goes to the first frame; `name` is read by neither and is dropped
        self.assertEqual(got, {"orders": {"carrier_id": "int", "weight": "float"}, "carriers": {"carrier_id": "int"}})
        # a probe that only lets `weight` live in carriers moves it there
        def probe(per_frame):
            if "weight" not in per_frame["carriers"]:
                raise KeyError("weight")
        got = callargs.infer_frame_schemas(mod.f, flat, probe)
        self.assertEqual(got["carriers"], {"carrier_id": "int", "weight": "float"})
        self.assertNotIn("weight", got["orders"])

    def test_single_frame_gives_none(self):
        d = tempfile.mkdtemp()
        p = Path(d) / "one.py"
        p.write_text("from __future__ import annotations\ndef f(df: pd.DataFrame):\n    return df[df['a'] > 1]\n")
        import importlib.util
        spec = importlib.util.spec_from_file_location("one", p)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertIsNone(callargs.infer_frame_schemas(mod.f, {"a": "int"}))


@unittest.skipUnless(pandas, "pandas needed")
class TwoFrames(_Files):
    BEFORE = '''
        def f(orders: pd.DataFrame, carriers: pd.DataFrame):
            return orders.merge(carriers, on="carrier_id")
    '''
    AFTER = '''
        def f(orders: pd.DataFrame, carriers: pd.DataFrame):
            return orders.merge(carriers, on="carrier_id", how="left")
    '''

    def test_c_left_vs_inner_join_planner(self):
        r = self.check(self.BEFORE, self.AFTER, "f", planner=True, schema="carrier_id=int,weight=float")
        self.assertEqual(r["status"], "FAIL_DIVERGENCE", r.get("reason"))
        self.assertTrue(r["frame_schemas_inferred"])
        self.assertIn("own inferred schema", " ".join(r["limits"]))

    def test_c_planner_off_has_no_new_keys(self):
        r = self.check(self.BEFORE, self.AFTER, "f", planner=False, schema="carrier_id=int,weight=float")
        self.assertNotIn("planner", r)
        self.assertNotIn("frame_schemas_inferred", r)
        self.assertNotIn("planner", r["record"])

    def test_two_frame_where_second_needs_its_own_column_runs(self):
        body = '''
            def f(orders: pd.DataFrame, customers: pd.DataFrame):
                return orders.merge(customers, on="cid").groupby("region", as_index=False)["amt"].sum()
        '''
        r = self.check(body, body.replace('["amt"].sum()', '.agg(amt=("amt", "sum"))'), "f", planner=True)
        self.assertEqual(r["status"], "PASS", r.get("reason"))
        self.assertGreater(r["inputs_checked"], 0)

    def test_replay_reproduces_planner_record(self):
        r = self.check(self.BEFORE, self.AFTER, "f", planner=True, schema="carrier_id=int,weight=float")
        self.assertTrue(r["record"].get("planner"))
        again = replay_record(r["record"])
        self.assertTrue(again["reproduced"], again)


@unittest.skipUnless(pandas, "pandas needed")
class ArgumentVariants(_Files):
    def test_d_scalar_threshold_boundary(self):
        before = '''
            def f(df: pd.DataFrame, cap):
                out = df[df["score"] > cap]
                return out[out["score"] < 100]
        '''
        after = before.replace("> cap", ">= cap")
        on = self.check(before, after, "f", planner=True, schema="score=int")
        self.assertEqual(on["status"], "FAIL_DIVERGENCE", on.get("reason"))
        self.assertIn("cap", on["counterexample"]["arguments"])
        self.assertIn("cap", on["planner"]["arg_variants"]["params"])
        self.assertIn("cap", " ".join(on["limits"]))
        off = self.check(before, after, "f", planner=False, schema="score=int")
        self.assertEqual(off["status"], "UNSURE")     # cap cannot be invented without the planner

    def test_e_dict_order_reversed_keys(self):
        before = '''
            def f(df: pd.DataFrame, calib: dict):
                out = df.copy()
                for k, v in calib.items():
                    out["x"] = out["x"] * v["scale"] + v["offset"]
                return out
        '''
        after = before.replace("calib.items()", "reversed(list(calib.items()))")
        v = callargs.arg_variants(_fn(before, "f"), _fn(after, "f"), {"x": "float", "y": "float"})
        self.assertTrue(any(list(d["calib"]) == list(reversed(list(_base(before, "calib", {"x": "float", "y": "float"})))) for d in v if "calib" in d))
        on = self.check(before, after, "f", planner=True, schema="x=float,y=float")
        self.assertEqual(on["status"], "FAIL_DIVERGENCE", on.get("reason"))

    def test_f_user_args_win(self):
        before = '''
            FIXWITNESS_ARGS = {"cap": 3}
            def f(df: pd.DataFrame, cap):
                return df[df["score"] > cap]
        '''
        r = self.check(before, before.replace("> cap", ">= cap"), "f", planner=True, schema="score=int")
        self.assertNotIn("cap", r["planner"]["arg_variants"]["params"])

    def test_g_override_never_leaks(self):
        before = '''
            def f(df: pd.DataFrame, cap):
                raise RuntimeError("boom")
        '''
        try:
            self.check(before, before, "f", planner=True, schema="score=int")
        except Exception:
            pass
        self.assertEqual(callargs._ARG_OVERRIDE, {})
        self.assertFalse(callargs._PLANNER[0])

    def test_h_flag_off_is_unchanged(self):
        body = '''
            def f(df: pd.DataFrame):
                return df[df["a"] > 1]
        '''
        a = self.check(body, body.replace("> 1", ">= 1"), "f", planner=False, schema="a=int")
        b = self.check(body, body.replace("> 1", ">= 1"), "f", planner=False, schema="a=int")
        for r in (a, b):
            self.assertNotIn("planner", r)
        self.assertEqual(a["proof"]["digest"], b["proof"]["digest"])
        self.assertEqual(a["status"], "FAIL_DIVERGENCE")


def _fn(src: str, name: str):
    d = tempfile.mkdtemp()
    p = Path(d) / "m.py"
    p.write_text("import pandas as pd\n" + textwrap.dedent(src))
    import importlib.util
    spec = importlib.util.spec_from_file_location("m_" + str(abs(hash(src))), p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return getattr(mod, name)


def _base(src: str, param: str, schema: dict):
    callargs.set_planner(True)
    try:
        fn = _fn(src, "f")
        return callargs._infer_dict_arg(fn, param, "dict", schema)
    finally:
        callargs.set_planner(False)


if __name__ == "__main__":
    unittest.main()
