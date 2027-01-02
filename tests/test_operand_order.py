"""A condition written the other way round is the same condition: nothing about it has to be exercised again."""
import pytest

pytest.importorskip("sqlglot")

import sqlglot

from fixwitness import coverage, sensitivity


def _same(a, b):
    x, y = (coverage._strip(sqlglot.parse_one(s, read="postgres")).sql() for s in (a, b))
    return x == y


@pytest.mark.parametrize("a,b", [
    ("a.x >= b.y - 1", "b.y - 1 <= a.x"),
    ("x = 1 and y = 2", "y = 2 and 1 = x"),
    ("p or q", "q or p"),
    ("x = 1 or (y = 2 and z = 3)", "(z = 3 and y = 2) or x = 1"),
    ("x > 1 /* one day */", "1 < x"),
])
def test_other_way_round(a, b):
    assert _same(a, b)


@pytest.mark.parametrize("a,b", [
    ("a.x = b.y", "a.y = b.x"),   # ordered with the table names on: these compare different columns
    ("x > 1", "x < 1"),
    ("x > 1", "1 > x"),
    ("x - y > 0", "y - x > 0"),
    ("p and q", "p or q"),
])
def test_not_the_same_condition(a, b):
    assert not _same(a, b)


def test_a_flipped_comparison_is_no_changed_part():
    parts, _ = sensitivity.changed_parts("select x from t where x <= 10 and y = 2",
                                         "select x from t where 2 = y and 10 >= x", "postgres")
    assert parts == []
