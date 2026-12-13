"""Declared constraints for pandas/Polars functions: parsing, legality, repair, and the PASS-with-caveat / ILLEGAL_INPUT logic."""
import json
import math
import tempfile
import unittest
from pathlib import Path

from fixwitness.equiv import declared as D
from fixwitness.equiv.adapter import Table

try:
    import pandas  # noqa: F401
    HAVE_PANDAS = True
except ImportError:
    HAVE_PANDAS = False

ONE = {"columns": {"id": {"dtype": "int", "not_null": True, "unique": True},
                   "qty": {"dtype": "float", "min": 0.0},
                   "tag": {"dtype": "str", "unique": True}},
       "unique_together": [["id", "qty"]], "min_rows": 1}


def frame(name="df", spec=ONE):
    return D.parse_declared({name: spec}).resolve([name])[name]


class ParseTests(unittest.TestCase):
    def test_forms(self):
        self.assertIsNone(D.parse_declared("id=int,name=str"))
        self.assertIsNone(D.parse_declared({"id": "int"}))
        self.assertEqual(list(D.parse_declared(ONE).frames), [""])           # one unnamed frame
        self.assertEqual(list(D.parse_declared({"a": ONE, "b": ONE}).frames), ["a", "b"])
        self.assertEqual(list(D.parse_declared(json.dumps({"a": ONE})).frames), ["a"])
        p = Path(tempfile.mkdtemp()) / "s.json"
        p.write_text(json.dumps({"a": ONE}))
        self.assertEqual(list(D.parse_declared(str(p)).frames), ["a"])

    def test_errors(self):
        with self.assertRaises(D.DeclaredError):
            D.parse_declared({"a": {"columns": {"x": {"dtype": "weird"}}}})
        with self.assertRaises(D.DeclaredError):
            D.parse_declared({"a": {"columns": {"x": {"dtype": "int"}}, "unique_together": [["nope"]]}})
        with self.assertRaises(D.DeclaredError):
            D.parse_declared({"a": {"columns": {"x": {"dtype": "int", "min": "zero"}}}})
        with self.assertRaises(D.DeclaredError):
            D.parse_declared({"a": ONE}).resolve(["other"])
        with self.assertRaises(D.DeclaredError):   # one column name, two kinds
            D.parse_declared({"a": {"columns": {"x": {"dtype": "int"}}}, "b": {"columns": {"x": {"dtype": "str"}}}}).kinds()

    def test_json_roundtrip(self):
        d = D.parse_declared({"a": ONE})
        again = D.parse_declared(d.to_json())
        self.assertEqual(again.to_json(), d.to_json())


class LegalityTests(unittest.TestCase):
    def breaks(self, rows, cols=("id", "qty", "tag"), spec=ONE):
        return D.frame_breaks("df", frame(spec=spec), Table(list(cols), rows))

    def test_legal(self):
        self.assertEqual(self.breaks([(1, 0.0, "a"), (2, 5.0, "b")]), [])

    def test_not_null_forbids_none_and_nan(self):
        self.assertTrue(self.breaks([(None, 1.0, "a")]))
        self.assertTrue(self.breaks([(float("nan"), 1.0, "a")]))

    def test_nullable_column_may_be_null(self):
        self.assertEqual(self.breaks([(1, None, "a"), (2, float("nan"), "b")]), [])

    def test_unique_ignores_nulls_but_not_values(self):
        self.assertEqual(self.breaks([(1, 1.0, None), (2, 1.0, None)]), [])             # several NULLs never collide
        self.assertTrue(self.breaks([(1, 1.0, "a"), (2, 1.0, "a")]))
        self.assertTrue(self.breaks([(1, 1.0, "a"), (1, 2.0, "b")]))                      # id is unique

    def test_unique_together_is_the_pair(self):
        spec = {"columns": {"a": {"dtype": "int"}, "b": {"dtype": "int"}}, "unique_together": [["a", "b"]]}
        self.assertEqual(self.breaks([(1, 1), (1, 2), (2, 1)], cols=("a", "b"), spec=spec), [])
        self.assertTrue(self.breaks([(1, 1), (1, 1)], cols=("a", "b"), spec=spec))
        self.assertEqual(self.breaks([(1, None), (1, None)], cols=("a", "b"), spec=spec), [])   # a NULL in the key never collides

    def test_min_is_inclusive_and_skips_missing(self):
        self.assertEqual(self.breaks([(1, 0.0, "a"), (2, None, "b"), (3, float("nan"), "c")]), [])
        self.assertTrue(self.breaks([(1, -0.5, "a")]))

    def test_min_rows_and_missing_column(self):
        self.assertTrue(self.breaks([]))
        self.assertTrue(D.frame_breaks("df", frame(), Table(["id", "qty"], [(1, 1.0)])))   # tag missing

    def test_none_frame_is_legal(self):
        self.assertEqual(D.frame_breaks("df", frame(), None), [])


class RepairTests(unittest.TestCase):
    def test_repair_makes_legal_and_keeps_nullable(self):
        f = frame()
        t = Table(["id", "qty", "tag"], [(None, -1.0, None), (None, 2.0, "x"), (3, 2.0, "x")])
        fixed = D.repair_frame(f, t)
        self.assertIsNotNone(fixed)
        self.assertEqual(D.frame_breaks("df", f, fixed), [])
        self.assertIsNone(fixed.rows[0][2])    # nullable column untouched

    def test_repair_pads_rows(self):
        f = frame(spec={"columns": {"id": {"dtype": "int", "unique": True}}, "min_rows": 3})
        fixed = D.repair_frame(f, Table(["id"], [(1,)]))
        self.assertEqual(len(fixed.rows), 3)
        self.assertEqual(D.frame_breaks("df", f, fixed), [])

    def test_repair_returns_none_when_a_column_is_missing(self):
        self.assertIsNone(D.repair_frame(frame(), Table(["id"], [(1,)])))


@unittest.skipUnless(HAVE_PANDAS, "needs pandas")
class EngineTests(unittest.TestCase):
    def run_pair(self, old, new, schema):
        from fixwitness.equiv import engine
        d = Path(tempfile.mkdtemp())
        (d / "old.py").write_text("import pandas as pd\n" + old)
        (d / "new.py").write_text("import pandas as pd\n" + new)
        return engine.verify_change(f"{d}/new.py:f", None, f"{d}/old.py:f", schema, None, 3, False, None)

    OLD = "def f(df: pd.DataFrame) -> pd.DataFrame:\n    return df.dropna(subset=['v']).sort_values('id').reset_index(drop=True)\n"
    NEW = "def f(df: pd.DataFrame) -> pd.DataFrame:\n    return df.sort_values('id').reset_index(drop=True)\n"
    NOTNULL = {"columns": {"id": {"dtype": "int", "not_null": True, "unique": True}, "v": {"dtype": "float", "not_null": True}}}
    NULLABLE = {"columns": {"id": {"dtype": "int", "not_null": True, "unique": True}, "v": {"dtype": "float"}}}

    def test_difference_only_on_illegal_input_is_pass_with_caveat(self):
        r = self.run_pair(self.OLD, self.NEW, self.NOTNULL)
        self.assertEqual(r["verdict"], "PASS", r)
        self.assertIn("v not_null", " ".join(r["assumed_constraints"]))
        self.assertIn("equivalent on all legal inputs", r["caveat"])
        self.assertTrue(r["illegal_counterexample"]["breaks"])
        from fixwitness.equiv.engine import summary_text
        self.assertIn("CAVEAT", summary_text(r))

    def test_same_change_on_a_nullable_column_still_fails(self):
        r = self.run_pair(self.OLD, self.NEW, self.NULLABLE)
        self.assertEqual(r["verdict"], "FAIL", r)
        self.assertNotIn("caveat", r)

    def test_no_declared_constraints_is_unchanged(self):
        r = self.run_pair(self.OLD, self.NEW, "id=int,v=float")
        self.assertEqual(r["verdict"], "FAIL")

    def test_too_small_legal_search_is_illegal_input(self):
        from fixwitness.equiv import engine
        saved = engine.MIN_LEGAL_INPUTS
        engine.MIN_LEGAL_INPUTS = 10 ** 6
        try:
            r = self.run_pair(self.OLD, self.NEW, self.NOTNULL)
        finally:
            engine.MIN_LEGAL_INPUTS = saved
        self.assertEqual(r["verdict"], "ILLEGAL_INPUT")
        self.assertEqual(r["status"], "ILLEGAL_INPUT")
        self.assertNotIn("caveat", r)

    def test_two_frame_function_with_per_frame_schemas(self):
        old = ("def f(h: pd.DataFrame, b: pd.DataFrame) -> pd.DataFrame:\n"
               "    b2 = b.drop_duplicates(subset=['bid'])\n"
               "    return h.merge(b2, on='bid', how='left').sort_values(['hid']).reset_index(drop=True)\n")
        new = ("def f(h: pd.DataFrame, b: pd.DataFrame) -> pd.DataFrame:\n"
               "    return h.merge(b, on='bid', how='left').sort_values(['hid']).reset_index(drop=True)\n")
        legal = {"h": {"columns": {"hid": {"dtype": "int", "not_null": True, "unique": True}, "bid": {"dtype": "int", "not_null": True}}},
                 "b": {"columns": {"bid": {"dtype": "int", "not_null": True, "unique": True}, "name": {"dtype": "str", "not_null": True}}}}
        r = self.run_pair(old, new, legal)
        self.assertEqual(r["verdict"], "PASS", r)
        self.assertTrue(r.get("caveat"))
        self.assertIn("b", r["illegal_counterexample"]["frames"])
        loose = json.loads(json.dumps(legal))
        loose["b"]["columns"]["bid"]["unique"] = False
        r2 = self.run_pair(old, new, loose)
        self.assertEqual(r2["verdict"], "FAIL", r2)

    def test_record_replays_and_detects_tampering(self):
        from fixwitness.equiv import engine
        d = Path(tempfile.mkdtemp())
        (d / "old.py").write_text("import pandas as pd\n" + self.OLD)
        (d / "new.py").write_text("import pandas as pd\n" + self.NEW)
        r = engine.verify_change(f"{d}/new.py:f", None, f"{d}/old.py:f", self.NOTNULL, None, 3, False, None)
        rec = r["record"]
        self.assertTrue(engine.replay_record(rec, f"{d}/old.py:f")["reproduced"])
        rec2 = json.loads(json.dumps(rec, default=repr))
        rec2["assumed_constraints"] = ["df.zzz not_null"]
        self.assertFalse(engine.replay_record(rec2, f"{d}/old.py:f")["reproduced"])

    def test_envelope_carries_the_caveat(self):
        from fixwitness.equiv import engine
        from fixwitness.proofenvelope import add
        r = self.run_pair(self.OLD, self.NEW, self.NOTNULL)
        out = Path(tempfile.mkdtemp())
        p = engine.dump_record(r, str(out))
        env = json.loads(Path(p).read_text())["envelope"]
        self.assertEqual(env["verdict"], "PASS")
        self.assertEqual(env["caveat"], r["caveat"])
        self.assertEqual(env["assumed_constraints"], r["assumed_constraints"])


class MathTests(unittest.TestCase):
    def test_nan_helper(self):
        self.assertTrue(D._missing(float("nan")))
        self.assertFalse(D._missing(0.0))
        self.assertTrue(math.isnan(float("nan")))


if __name__ == "__main__":
    unittest.main()
