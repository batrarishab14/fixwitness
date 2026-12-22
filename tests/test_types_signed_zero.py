"""-0.0 and 0.0 are one cell in an unordered compare (rows are paired by a sort key)."""
import unittest
from decimal import Decimal

from fixwitness.equiv.adapter import Table
from fixwitness.equiv.types import compare_tables


class SignedZeroTest(unittest.TestCase):
    def test_negative_zero_rows_pair_with_zero_rows(self):
        before = Table(["k", "v"], [(1, 0.0), (2, -0.5), (3, 1.0)])
        after = Table(["k", "v"], [(3, 1.0), (1, -0.0), (2, -0.5)])
        self.assertEqual(compare_tables(before, after), [])

    def test_decimal_zero_of_another_scale_pairs(self):
        before = Table(["v", "w"], [(Decimal("0.00"), "a"), (Decimal("-1"), "a")])
        after = Table(["v", "w"], [(Decimal("-1"), "a"), (Decimal("-0"), "a")])
        self.assertEqual(compare_tables(before, after), [])

    def test_a_real_difference_is_still_reported(self):
        before = Table(["v"], [(0.0,), (1.0,)])
        after = Table(["v"], [(0.0,), (2.0,)])
        self.assertNotEqual(compare_tables(before, after), [])


if __name__ == "__main__":
    unittest.main()
