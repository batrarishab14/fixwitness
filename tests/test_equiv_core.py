"""Tests for the stack-agnostic equivalence core (src/fixwitness/equiv). unittest, as CI runs them."""

import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest import mock

from fixwitness.equiv import (
    Adapter, Table, adapters_for, cells_equal, compare_tables, normalize_cell, register,
)
from fixwitness.equiv import adapter as adapter_mod


class _Stub:
    name = "stub"

    def __init__(self, suffix):
        self.suffix = suffix

    def detect(self, path):
        return path.endswith(self.suffix)

    def load(self, path, side):
        return side

    def make_inputs(self, schema, sample, n):
        return []

    def run(self, artifact, inputs):
        return Table(["x"], [])


class EquivCoreTests(unittest.TestCase):
    def test_nulls_are_one_kind(self):
        self.assertTrue(cells_equal(None, float("nan")))
        self.assertTrue(cells_equal(None, None))
        self.assertFalse(cells_equal(None, ""))
        self.assertFalse(cells_equal(None, 0))

    def test_floats_within_tolerance_match_and_real_differences_do_not(self):
        self.assertTrue(cells_equal(0.1 + 0.2, 0.3))
        self.assertFalse(cells_equal(1.0, 1.1))
        self.assertTrue(cells_equal(float("inf"), float("inf")))
        self.assertFalse(cells_equal(float("inf"), 1e308))

    def test_kinds_never_coerce(self):
        self.assertFalse(cells_equal("1", 1))
        self.assertFalse(cells_equal(True, 1))
        self.assertFalse(cells_equal("2024-01-01", datetime(2024, 1, 1)))

    def test_decimals_compare_by_value(self):
        self.assertTrue(cells_equal(Decimal("1.10"), Decimal("1.1")))
        self.assertTrue(cells_equal(Decimal("1.1"), 1.1))

    def test_aware_datetimes_compare_in_utc_and_naive_never_equals_aware(self):
        utc = datetime(2024, 3, 1, 12, tzinfo=timezone.utc)
        plus_two = datetime(2024, 3, 1, 14, tzinfo=timezone(timedelta(hours=2)))
        self.assertTrue(cells_equal(utc, plus_two))
        self.assertFalse(cells_equal(utc, datetime(2024, 3, 1, 12)))

    def test_compare_ignores_row_order_by_default_and_respects_it_when_asked(self):
        a = Table(["id", "v"], [(1, "x"), (2, "y")])
        b = Table(["id", "v"], [(2, "y"), (1, "x")])
        self.assertEqual(compare_tables(a, b), [])
        self.assertNotEqual(compare_tables(a, b, ordered=True), [])

    def test_compare_reports_column_row_count_and_cell_differences(self):
        a = Table(["id", "v"], [(1, 5.0), (2, None)])
        self.assertEqual(compare_tables(a, Table(["id", "w"], [(1, 5.0), (2, None)]))[0].kind, "columns")
        self.assertEqual(compare_tables(a, Table(["id", "v"], [(1, 5.0)]))[0].kind, "row_count")
        diffs = compare_tables(a, Table(["id", "v"], [(1, 5.0), (2, 0.0)]))
        self.assertEqual(len(diffs), 1)
        self.assertEqual((diffs[0].kind, diffs[0].column), ("cell", "v"))

    def test_table_rejects_ragged_rows(self):
        with self.assertRaises(ValueError):
            Table(["a", "b"], [(1,)])

    def test_normalize_cell_maps_nan_to_none_and_keeps_numbers(self):
        self.assertIsNone(normalize_cell(float("nan")))
        self.assertEqual(normalize_cell(3), 3)


class RegistryTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(adapter_mod, "_REGISTRY", [])
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_register_rejects_objects_missing_the_contract(self):
        with self.assertRaises(TypeError):
            register(object())

    def test_adapters_for_returns_only_claiming_adapters(self):
        register(_Stub(".sql"))
        register(_Stub(".py"))
        self.assertEqual([a.suffix for a in adapters_for("models/orders.sql")], [".sql"])
        self.assertEqual(adapters_for("README.md"), [])

    def test_stub_satisfies_the_protocol(self):
        self.assertIsInstance(_Stub(".sql"), Adapter)


if __name__ == "__main__":
    unittest.main()
