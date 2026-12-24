"""spark-column: PySpark functions that return a Column, old vs new. Needs pyspark and Java (skipped without)."""
import tempfile
import textwrap
import unittest
from pathlib import Path

from fixwitness import sparkcolumn
from fixwitness.equiv import pyspark_adapter as pa

RUNNABLE = pa.available() is None
HEAD = "from pyspark.sql import Column, functions as F\n"
BODY = """
def rule(column: str | Column, strict: bool = False) -> Column:
    c = F.col(column) if isinstance(column, str) else column
    return {expr}
"""


def make(tmp, name, body):
    d = Path(tmp) / name
    d.mkdir()
    (d / "m.py").write_text(HEAD + textwrap.dedent(body))
    return str(d)


class CompareTests(unittest.TestCase):
    """compare() needs no Spark."""

    def test_fatal_side_is_unverified(self):
        r = sparkcolumn.compare({"fatal": "cannot bind parameter x"}, {})
        self.assertEqual(r["status"], "UNVERIFIED")
        self.assertIn("old version", r["reason"])

    def test_constant_outputs_prove_nothing(self):
        o = {"long#0": {"names": ["a"], "type": "t", "rows": ["None", "None"], "stable": True}}
        self.assertEqual(sparkcolumn.compare(o, dict(o))["status"], "UNVERIFIED")

    def test_unstable_is_skipped_not_same(self):
        o = {"long#0": {"names": ["a"], "type": "t", "rows": ["1", "2"], "stable": False}}
        self.assertEqual(sparkcolumn.compare(o, dict(o))["status"], "UNVERIFIED")

    def test_one_sided_error_differs_both_errors_ignored(self):
        ok = {"names": ["a"], "type": "t", "rows": ["1", "2"], "stable": True}
        r = sparkcolumn.compare({"long#0": ok, "date#0": {"error": "x"}}, {"long#0": ok, "date#0": {"error": "y"}})
        self.assertEqual(r["status"], "SAME")
        r = sparkcolumn.compare({"long#0": ok}, {"long#0": {"error": "boom"}})
        self.assertEqual(r["status"], "DIFFERS")


@unittest.skipUnless(RUNNABLE, "needs pyspark and Java")
class SparkTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_boundary_change_differs_and_same_code_is_same(self):
        o = make(self.tmp.name, "o", BODY.format(expr="c >= 0"))
        n = make(self.tmp.name, "n", BODY.format(expr="c > 0"))
        self.assertEqual(sparkcolumn.check(o, n, "m.py", "rule")["status"], "DIFFERS")
        self.assertEqual(sparkcolumn.check(o, o, "m.py", "rule")["status"], "SAME")

    def test_clock_function_is_not_reported_as_a_difference(self):
        o = make(self.tmp.name, "o", BODY.format(expr="F.current_timestamp()"))
        self.assertEqual(sparkcolumn.check(o, o, "m.py", "rule")["status"], "UNVERIFIED")


if __name__ == "__main__":
    unittest.main()


class SignatureTests(unittest.TestCase):
    ok = {"names": ["a"], "type": "t", "rows": ["1", "2"], "stable": True}

    def test_required_parameter_added_is_unverified(self):
        r = sparkcolumn.compare({"__params": ["column"], "long#0": self.ok},
                                {"__params": ["column", "bits"], "long#0": self.ok})
        self.assertEqual(r["status"], "UNVERIFIED")
        self.assertIn("required parameters changed", r["reason"])

    def test_optional_parameter_added_compares_base_calls_only(self):
        bad = {"names": ["a"], "type": "t", "rows": ["9", "9"], "stable": True}
        r = sparkcolumn.compare({"__params": ["column"], "long#0": self.ok},
                                {"__params": ["column", "flag="], "long#0": self.ok, "long#1": bad})
        self.assertEqual(r["status"], "SAME")


@unittest.skipUnless(RUNNABLE, "needs pyspark and Java")
class DictParameterTests(unittest.TestCase):
    def test_config_dict_keys_are_found_and_a_changed_branch_is_caught(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        body = """
def rule(input_col, transform, context) -> Column:
    if context["dataset"] == "b":
        return F.col(input_col) + transform["value"] + {extra}
    return F.col(input_col)
"""
        o = make(tmp.name, "o", body.format(extra="0"))
        n = make(tmp.name, "n", body.format(extra="1"))
        r = sparkcolumn.check(o, n, "m.py", "rule")
        self.assertEqual(r["status"], "DIFFERS", r)
        self.assertEqual(sparkcolumn.check(o, o, "m.py", "rule")["status"], "SAME")

    def test_unused_parameter_is_bound_to_none(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        body = """
def rule(input_col, context) -> Column:
    return F.col(input_col) + {n}
"""
        o = make(tmp.name, "o", body.format(n="1"))
        n = make(tmp.name, "n", body.format(n="2"))
        self.assertEqual(sparkcolumn.check(o, n, "m.py", "rule")["status"], "DIFFERS")


@unittest.skipUnless(RUNNABLE, "needs pyspark and Java")
class AnsiTests(unittest.TestCase):
    def test_a_change_visible_only_with_ansi_off_is_found(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        body = """
def rule(column: str | Column) -> Column:
    return {expr}
"""
        o = make(tmp.name, "o", body.format(expr='F.col(column).cast("int").isNull()'))
        n = make(tmp.name, "n", body.format(expr='F.col(column).try_cast("int").isNull()'))
        r = sparkcolumn.check(o, n, "m.py", "rule")
        self.assertEqual(r["status"], "DIFFERS", r)


class ClockTextTests(unittest.TestCase):
    def test_a_time_quoted_in_a_message_is_not_a_difference(self):
        def side(t):
            return {"__params": ["c"], "string#0": {"names": ["a"], "type": "string", "stable": True,
                                                    "rows": ["None", f"\"Value 'x' is after '{t}'\"", "'b'"]}}
        r = sparkcolumn.compare(side("2026-12-24 07:37:09"), side("2026-12-24 07:37:39"))
        self.assertEqual(r["status"], "SAME", r)

    def test_a_changed_value_next_to_a_time_still_differs(self):
        o = {"__params": ["c"], "string#0": {"names": ["a"], "type": "string", "stable": True,
                                            "rows": ["\"is after '2026-12-24 07:37:09'\"", "'b'"]}}
        n = {"__params": ["c"], "string#0": {"names": ["a"], "type": "string", "stable": True,
                                            "rows": ["\"is after '2026-12-24 07:37:39'\"", "'c'"]}}
        self.assertEqual(sparkcolumn.compare(o, n)["status"], "DIFFERS")
