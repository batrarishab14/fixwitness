import json
from pathlib import Path

import pytest

import unittest
try:   # unittest discover (the main CI job) treats pytest.skip at import time as an error, so skip the unittest way
    import sqlglot, duckdb  # noqa: F401
except ImportError as _e:
    raise unittest.SkipTest(f"needs sqlglot and duckdb: {_e}")

from fixwitness.transfer import transfer_notes
from fixwitness.sqlequiv import check_equivalence, render

BENCH = Path(__file__).resolve().parent.parent / "benchmark" / "transfer"


def test_other_dialects_get_no_notes():
    assert transfer_notes(["select 1/0"], "postgres") == []
    assert transfer_notes(["select 1/0"], None) == []


def test_clean_sql_says_it_is_emulated_only():
    notes = transfer_notes(["select a from t order by a"], "snowflake")
    assert len(notes) == 1 and "not run on snowflake" in notes[0] and "no construct known to differ" in notes[0]


@pytest.mark.parametrize("dialect,sql,word", [
    ("bigquery", "select a / b from t", "division"),
    ("snowflake", "select a / b from t", "division"),
    ("bigquery", "select round(x * 1.005, 2) from t", "decimal literal"),
    ("bigquery", "select substr(s, 0, 2) from t", "SUBSTR"),
    ("bigquery", "select sum(n) from t", "SUM of integers"),
    ("bigquery", "select arr[offset(5)] from t", "OFFSET"),
    ("snowflake", "select cast(n as int) from t", "CAST AS INT"),
    ("snowflake", "select 9223372036854775807 + 1", "large integer"),
])
def test_known_difference_is_flagged(dialect, sql, word):
    assert any(word in n for n in transfer_notes([sql], dialect)), transfer_notes([sql], dialect)


def test_safe_forms_not_flagged():
    assert not any("OFFSET" in n for n in transfer_notes(["select arr[safe_offset(5)] from t"], "bigquery"))
    assert not any("division" in n for n in transfer_notes(["select safe_divide(a, b) from t"], "bigquery"))


def test_sql_equiv_record_and_text_carry_the_note():
    schema = {"t": {"a": "integer", "b": "integer"}}
    rec = check_equivalence("select a / b as r from t", "select a / b as r from t", schema, "bigquery", "bigquery", max_inputs=5)
    assert any(n.startswith("dialect transfer:") for n in rec["notes"])
    assert "note: this verdict is from bigquery SQL" in render(rec)


def test_probe_results_are_committed_and_consistent():
    res = json.loads((BENCH / "results.json").read_text())
    probes = {r["id"] for r in res}
    from fixwitness import transfer
    cited = set()
    for d in transfer.WAREHOUSES:
        for rule in transfer._rules(d):
            cited.update(rule[4])
    assert cited <= probes, cited - probes
    # every cited probe is one where the emulation really differs from the documented result
    cls = {r["id"]: r["class"] for r in res}
    assert all(cls[p] != "match" for p in cited), {p: cls[p] for p in cited}
