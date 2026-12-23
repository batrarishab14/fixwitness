"""Regression tests."""
from __future__ import annotations

import inspect

import pytest

pytest.importorskip("duckdb")
pytest.importorskip("sqlglot")

from fixwitness.sqlequiv import check_equivalence  # noqa: E402

pytestmark = pytest.mark.skipif("require_coverage" not in inspect.signature(check_equivalence).parameters,
                                reason="coverage gate not built")

S = {"t": {"id": "integer", "status": "text", "a": "integer", "b": "integer"}}


def test_cte_column_condition_exercised_does_not_block():
    old = "with x as (select id, status from t) select id from x where not status in ('cancelled', 'draft')"
    new = "with x as (select id, status from t) select id from x where status <> 'cancelled' and status <> 'draft'"
    rec = check_equivalence(old, new, S, max_inputs=100, require_coverage=True)
    assert rec["verdict"] == "equivalent", rec.get("coverage_gate")
    assert not [b for b in rec["coverage_gate"]["blockers"] if b["reason"] == "unresolved column"]


def test_two_column_condition_behind_cte_still_blocks():
    old = "with x as (select id, a, b from t) select id from x where a < b + 7"
    new = "with x as (select id, a, b from t) select id from x where a <= b + 7"
    rec = check_equivalence(old, new, S, max_inputs=100, require_coverage=True)
    assert rec["verdict"] != "equivalent"
