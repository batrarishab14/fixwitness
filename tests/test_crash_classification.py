"""Crash classification in the equivalence driver: one-side crash is loud (not silent); crash on both sides is not a diff."""
from fixwitness.equiv import driver
from fixwitness.equiv.adapter import Table


class _Fake:
    name = "fake"

    def __init__(self, before, after):
        self._fns = {"before": before, "after": after}

    def load(self, path, side):
        return self._fns[side]

    def make_inputs(self, schema, sample, n):
        return [Table(["x"], [(1,), (2,)])]

    def run(self, fn, tables):
        return fn(tables[0])


def _ok(t):
    return Table(["x"], [(r[0] * 2,) for r in t.rows])


def _crash_a(t):
    raise ValueError("boom")


def _crash_b(t):
    raise KeyError("different message, same kind of failure")


def test_crash_on_one_side_is_loud_not_a_silent_diff():
    res = driver.check(_Fake(_ok, _crash_a), "p", "q", {"x": "int"})
    assert res["counterexample"] is None
    assert res["loud_inputs"] == 1
    assert res["both_error_inputs"] == 0


def test_crash_on_both_sides_is_not_a_difference_even_with_different_messages():
    res = driver.check(_Fake(_crash_a, _crash_b), "p", "q", {"x": "int"})
    assert res["counterexample"] is None
    assert res["both_error_inputs"] == 1
    assert res["loud_inputs"] == 0


def test_silent_difference_still_fails():
    def off_by_one(t):
        return Table(["x"], [(r[0] * 2 + 1,) for r in t.rows])
    res = driver.check(_Fake(_ok, off_by_one), "p", "q", {"x": "int"})
    assert res["counterexample"] is not None
