"""A run that raises in the new code is reported as an error, never as an output column rename.

Regression: F3_18 showed "output column names changed: [...] -> ['__error__']"."""
from fixwitness.equiv.types import Table, compare_tables


def test_new_code_error_is_reported_as_error_not_column_rename():
    before = Table(["ticker", "date", "close", "ma3"], [("A", "2024-01-01", 1.0, 1.0)])
    after = Table(["__error__"], [("BinderException: no such column",)])
    diffs = compare_tables(before, after)
    assert [d.kind for d in diffs] == ["error"]
    assert "new code raises an error" in diffs[0].detail
    assert "output column names changed" not in diffs[0].detail
    assert "BinderException" in diffs[0].detail


def test_real_column_rename_still_reported_as_columns():
    before = Table(["region", "total"], [("EU", 1.0)])
    after = Table(["region", "revenue"], [("EU", 1.0)])
    diffs = compare_tables(before, after)
    assert [d.kind for d in diffs] == ["columns"]
    assert "output column names changed" in diffs[0].detail


def test_both_versions_raising_is_not_a_difference():
    before = Table(["__error__"], [("ValueError: empty frame",)])
    after = Table(["__error__"], [("KeyError: 'returned'",)])
    assert compare_tables(before, after) == []
