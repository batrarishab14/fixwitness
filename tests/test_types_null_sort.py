"""Regression tests."""
import math
import unittest
from datetime import datetime
from decimal import Decimal

from fixwitness.equiv.adapter import Table
from fixwitness.equiv.types import compare_tables


class NullSortTest(unittest.TestCase):
    def test_none_on_one_side_nan_on_the_other_pairs(self):
        before = Table(["k", "x"], [(None, 1.0), ("a", 2.0)])
        after = Table(["k", "x"], [(float("nan"), 1.0), ("a", 2.0)])
        self.assertEqual(compare_tables(before, after), [])

    def test_shape_seen_in_the_upgrade_run(self):
        # gs-quant sort_risk / extract_event_payload: key column None under pandas 2, NaN under pandas 3
        nan = math.nan
        before = Table(["k", "x", "y", "s"], [(None, nan, None, None), ("", 1.5, 0, None), (None, 0.0, 0, None), ("", 0.0, 0, None)])
        after = Table(["k", "x", "y", "s"], [(nan, nan, None, None), ("", 1.5, 0, None), (nan, 0.0, 0, None), ("", 0.0, 0, None)])
        self.assertEqual(compare_tables(before, after), [])

    def test_nat_and_decimal_nan_pair_with_none(self):
        class NaTType:   # stands in for pandas.NaT without importing pandas
            def __repr__(self):
                return "NaT"
        before = Table(["t", "v"], [(None, "z"), (datetime(2020, 1, 1), "a")])
        after = Table(["t", "v"], [(NaTType(), "z"), (datetime(2020, 1, 1), "a")])
        self.assertEqual(compare_tables(before, after), [])
        before = Table(["d", "v"], [(None, "z"), (Decimal("1"), "a")])
        after = Table(["d", "v"], [(Decimal("NaN"), "z"), (Decimal("1"), "a")])
        self.assertEqual(compare_tables(before, after), [])

    def test_a_real_difference_next_to_a_null_is_still_reported(self):
        before = Table(["k", "x"], [(None, 1.0), ("a", 2.0)])
        after = Table(["k", "x"], [(float("nan"), 1.0), ("a", 3.0)])
        self.assertNotEqual(compare_tables(before, after), [])

    def test_null_against_a_value_is_still_reported(self):
        before = Table(["k", "x"], [(None, 1.0), ("a", 2.0)])
        after = Table(["k", "x"], [("b", 1.0), ("a", 2.0)])
        self.assertNotEqual(compare_tables(before, after), [])


if __name__ == "__main__":
    unittest.main()
