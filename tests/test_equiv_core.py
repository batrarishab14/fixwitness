"""Tests for the stack-agnostic equivalence core (src/fixwitness/equiv)."""

import math
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from fixwitness.equiv import (
    Adapter, Table, adapters_for, cells_equal, compare_tables, normalize_cell, register,
)
from fixwitness.equiv import adapter as adapter_mod


def test_nulls_are_one_kind():
    assert cells_equal(None, float("nan"))
    assert cells_equal(None, None)
    assert not cells_equal(None, "")
    assert not cells_equal(None, 0)


def test_floats_within_tolerance_match_and_real_differences_do_not():
    assert cells_equal(0.1 + 0.2, 0.3)
    assert not cells_equal(1.0, 1.1)
    assert cells_equal(float("inf"), float("inf"))
    assert not cells_equal(float("inf"), 1e308)


def test_kinds_never_coerce():
    assert not cells_equal("1", 1)
    assert not cells_equal(True, 1)
    assert not cells_equal("2024-01-01", datetime(2024, 1, 1))


def test_decimals_compare_by_value():
    assert cells_equal(Decimal("1.10"), Decimal("1.1"))
    assert cells_equal(Decimal("1.1"), 1.1)


def test_aware_datetimes_compare_in_utc_and_naive_never_equals_aware():
    utc = datetime(2024, 3, 1, 12, tzinfo=timezone.utc)
    plus_two = datetime(2024, 3, 1, 14, tzinfo=timezone(timedelta(hours=2)))
    assert cells_equal(utc, plus_two)
    assert not cells_equal(utc, datetime(2024, 3, 1, 12))


def test_compare_ignores_row_order_by_default_and_respects_it_when_asked():
    a = Table(["id", "v"], [(1, "x"), (2, "y")])
    b = Table(["id", "v"], [(2, "y"), (1, "x")])
    assert compare_tables(a, b) == []
    assert compare_tables(a, b, ordered=True) != []


def test_compare_reports_column_row_count_and_cell_differences():
    a = Table(["id", "v"], [(1, 5.0), (2, None)])
    assert compare_tables(a, Table(["id", "w"], [(1, 5.0), (2, None)]))[0].kind == "columns"
    assert compare_tables(a, Table(["id", "v"], [(1, 5.0)]))[0].kind == "row_count"
    diffs = compare_tables(a, Table(["id", "v"], [(1, 5.0), (2, 0.0)]))
    assert len(diffs) == 1
    assert (diffs[0].kind, diffs[0].column) == ("cell", "v")


def test_table_rejects_ragged_rows():
    with pytest.raises(ValueError):
        Table(["a", "b"], [(1,)])


def test_normalize_cell_maps_nan_to_none_and_keeps_numbers():
    assert normalize_cell(float("nan")) is None
    assert normalize_cell(3) == 3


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


@pytest.fixture
def clean_registry(monkeypatch):
    monkeypatch.setattr(adapter_mod, "_REGISTRY", [])
    yield


def test_register_rejects_objects_missing_the_contract(clean_registry):
    with pytest.raises(TypeError):
        register(object())


def test_adapters_for_returns_only_claiming_adapters(clean_registry):
    register(_Stub(".sql"))
    register(_Stub(".py"))
    assert [a.suffix for a in adapters_for("models/orders.sql")] == [".sql"]
    assert adapters_for("README.md") == []


def test_stub_satisfies_the_protocol():
    assert isinstance(_Stub(".sql"), Adapter)
