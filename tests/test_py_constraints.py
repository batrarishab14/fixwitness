"""Python SCHEMA constraints: not_null / unique / min, per-table dicts, and the ILLEGAL_INPUT verdict."""
import json
import tempfile
import textwrap
import unittest
from pathlib import Path

from fixwitness.equiv.engine import parse_schema, replay_record, summary_text, verify_change
from fixwitness.equiv.pyconstraints import frames_break, split_spec
from fixwitness.equiv.adapter import Table

try:
    import pandas  # noqa: F401
except ImportError:
    pandas = None
try:
    import polars  # noqa: F401
except ImportError:
    polars = None


class SpecTests(unittest.TestCase):
    def test_flat_old_form_declares_nothing(self):
        self.assertEqual(split_spec({"a": "int", "b": "str"}), ({"a": "int", "b": "str"}, {}))
        self.assertEqual(parse_schema({"a": "int"}), {"a": "int"})

    def test_column_dicts(self):
        kinds, cons = split_spec({"id": {"kind": "int", "not_null": True, "unique": True}, "q": {"kind": "int", "min": 0}, "n": "str"})
        self.assertEqual(kinds, {"id": "int", "q": "int", "n": "str"})
        self.assertEqual(cons, {"*": {"id": {"not_null": True, "unique": True}, "q": {"min": 0}}})
        self.assertEqual(parse_schema({"id": {"kind": "int", "unique": True}}), {"id": "int"})

    def test_per_table(self):
        kinds, cons = split_spec({"orders": {"id": {"kind": "int", "unique": True}, "v": "float"},
                                  "promos": {"id": "int", "pct": {"kind": "float", "min": 0}}})
        self.assertEqual(kinds, {"id": "int", "v": "float", "pct": "float"})
        self.assertEqual(cons, {"orders": {"id": {"unique": True}}, "promos": {"pct": {"min": 0}}})

    def test_bad_kind_still_rejected(self):
        with self.assertRaises(Exception):
            parse_schema({"a": {"kind": "nope"}})

    def test_breaks_semantics(self):
        cons = {"*": {"id": {"not_null": True, "unique": True}, "q": {"min": 0}}}
        t = lambda rows: Table(["id", "q"], rows)   # noqa: E731
        self.assertEqual(frames_break([t([(1, 0), (2, None)])], ["df"], cons), [])
        self.assertTrue(frames_break([t([(1, 0), (1, 1)])], ["df"], cons))
        self.assertTrue(frames_break([t([(None, 0)])], ["df"], cons))
        self.assertTrue(frames_break([t([(1, -1)])], ["df"], cons))
        self.assertEqual(frames_break([t([(1, float("nan")), (2, float("nan"))])], ["df"], {"*": {"q": {"min": 0}}}), [])  # NaN is missing, not below min


def _write(d: Path, name: str, body: str) -> str:
    p = d / name
    p.write_text(textwrap.dedent(body))
    return str(p)


@unittest.skipIf(pandas is None, "needs pandas")
class VerdictTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def pair(self, schema_line: str, old_body: str, new_body: str, params="df: pd.DataFrame"):
        head = "import pandas as pd\n" + schema_line + "\n"
        old = _write(self.d, "old.py", head + f"def f({params}):\n    {old_body}\n")
        new = _write(self.d, "new.py", head + f"def f({params}):\n    {new_body}\n")
        return verify_change(new + ":f", None, old + ":f", None, None, 3, False, None)

    def test_null_in_not_null_is_pass_with_caveat(self):
        sch = 'SCHEMA = {"id": {"kind": "int", "not_null": True}, "v": {"kind": "float", "not_null": True}}'
        res = self.pair(sch, "return df.dropna(subset=['v'])", "return df")
        self.assertEqual(res["verdict"], "PASS", summary_text(res))   # PASS with a caveat
        self.assertIn("CAVEAT", summary_text(res))
        self.assertTrue(res["assumed_constraints"])
        self.assertTrue(res["illegal_counterexample"])

    def test_same_without_constraint_fails(self):
        res = self.pair('SCHEMA = {"id": "int", "v": "float"}', "return df.dropna(subset=['v'])", "return df")
        self.assertEqual(res["verdict"], "FAIL")

    def test_duplicate_key_is_pass_with_caveat(self):
        sch = 'SCHEMA = {"id": {"kind": "int", "unique": True, "not_null": True}, "v": "int"}'
        res = self.pair(sch, "return df.drop_duplicates('id')", "return df")
        self.assertEqual(res["verdict"], "PASS", summary_text(res))
        self.assertTrue(res.get("caveat"))

    def test_min_is_pass_with_caveat(self):
        sch = 'SCHEMA = {"id": "int", "q": {"kind": "int", "min": 0, "not_null": True}}'
        res = self.pair(sch, "return df[df['q'] >= 0]", "return df")
        self.assertEqual(res["verdict"], "PASS", summary_text(res))
        self.assertTrue(res.get("caveat"))

    def test_real_bug_on_legal_input_still_fails(self):
        sch = 'SCHEMA = {"id": {"kind": "int", "not_null": True, "unique": True}, "q": {"kind": "int", "not_null": True, "min": 0}}'
        res = self.pair(sch, "return df[df['q'] > 5]", "return df[df['q'] >= 5]")
        self.assertEqual(res["verdict"], "FAIL", summary_text(res))

    def test_equal_code_passes_and_nullable_still_gets_nulls(self):
        sch = 'SCHEMA = {"id": {"kind": "int", "not_null": True}, "v": "float"}'
        res = self.pair(sch, "return df.assign(w=df['v'] + 1)", "return df.assign(w=1 + df['v'])")
        self.assertEqual(res["verdict"], "PASS")
        res = self.pair(sch, "return df.dropna(subset=['v'])", "return df")   # v is nullable: a real difference
        self.assertEqual(res["verdict"], "FAIL")

    def test_per_table_two_frames(self):
        # the derived second frame repeats a key; with `right.id` declared unique that frame is illegal, so the
        # drop_duplicates difference only exists on illegal data
        sch = ('SCHEMA = {"left": {"id": {"kind": "int", "not_null": True}, "a": {"kind": "int", "not_null": True}},'
               ' "right": {"id": {"kind": "int", "unique": True, "not_null": True}, "b": {"kind": "int", "not_null": True}}}')
        res = self.pair(sch, "return left.merge(right, on='id', how='left')",
                        "return left.merge(right.drop_duplicates('id'), on='id', how='left')",
                        params="left: pd.DataFrame, right: pd.DataFrame")
        self.assertEqual(res["verdict"], "PASS", res)
        self.assertTrue(res.get("caveat"))
        flat = ('SCHEMA = {"id": {"kind": "int", "not_null": True}, "a": {"kind": "int", "not_null": True}, "b": {"kind": "int", "not_null": True}}')
        res = self.pair(flat, "return left.merge(right, on='id', how='left')",
                        "return left.merge(right.drop_duplicates('id'), on='id', how='left')",
                        params="left: pd.DataFrame, right: pd.DataFrame")
        self.assertEqual(res["verdict"], "FAIL")   # no uniqueness declared: duplicates are legal and the change is real

    def test_caveat_pass_replays(self):
        sch = 'SCHEMA = {"id": {"kind": "int", "not_null": True}, "v": {"kind": "float", "not_null": True}}'
        res = self.pair(sch, "return df.dropna(subset=['v'])", "return df")
        self.assertEqual(res["verdict"], "PASS")
        again = replay_record(res["record"], str(self.d / "old.py") + ":f")
        self.assertTrue(again["reproduced"], again)


if __name__ == "__main__":
    unittest.main()
