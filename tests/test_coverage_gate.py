"""Regression tests."""
from __future__ import annotations

import json
import subprocess
import sys

import pytest

pytest.importorskip("duckdb")
pytest.importorskip("sqlglot")

import inspect  # noqa: E402

from fixwitness.sqlequiv import check_equivalence  # noqa: E402

pytestmark = pytest.mark.skipif("require_coverage" not in inspect.signature(check_equivalence).parameters,
                                reason="coverage gate (job COVGATE) not built yet")

S = {"t": {"id": "integer", "a": "integer", "b": "integer", "v": "integer", "code": "text"}}
N = 100


def _gate(old, new, schema=S, dialect=None, **kw):
    return check_equivalence(old, new, schema, old_dialect=dialect, new_dialect=dialect, max_inputs=N,
                             require_coverage=True, **kw)


def _kinds(rec):
    return {b["kind"] for b in rec["coverage_gate"]["blockers"]}


def test_flag_off_is_byte_identical():
    pairs = [("select id from t where v > 0", "select id from t where v >= 1"),
             ("select id from t where a < b + 7", "select id from t where a <= b + 7"),
             ("select id, coalesce(a, 0) + b as x from t", "select id, coalesce(a + b, b) as x from t")]
    for o, n in pairs:
        base = check_equivalence(o, n, S, max_inputs=N)
        off = check_equivalence(o, n, S, max_inputs=N, require_coverage=False)
        base.pop("versions", None)
        off.pop("versions", None)
        assert json.dumps(base, sort_keys=True, default=str) == json.dumps(off, sort_keys=True, default=str)
        assert "coverage_gate" not in off


def test_covered_integer_rewrite_stays_equivalent():
    rec = _gate("select id from t where v > 0", "select id from t where v >= 1")
    assert rec["verdict"] == "equivalent"
    assert rec["coverage_gate"]["version"] == 1
    assert rec["coverage_gate"]["blockers"] == []


def test_unchanged_two_column_condition_does_not_block():
    # pdiff.extract_atoms reports `a < b` as unresolved ("two columns") on BOTH sides; it did not change, so no blocker
    rec = _gate("select id from t where a < b and v > 0", "select id from t where a < b and v >= 1")
    assert rec["verdict"] == "equivalent"
    assert rec["coverage_gate"]["blockers"] == []


def test_projection_rewrite_with_nulls_reached_stays_equivalent():
    rec = _gate("select id, coalesce(a, 0) + b as x from t", "select id, coalesce(a + b, b) as x from t")
    assert rec["verdict"] == "equivalent"
    assert rec["coverage_gate"]["blockers"] == []


def test_changed_two_column_condition_is_never_same():
    # a wrong edit (differs when a = b + 7) that main calls equivalent with and without --planner
    rec = _gate("select id from t where a < b + 7", "select id from t where a <= b + 7")
    assert rec["verdict"] != "equivalent"
    if rec["verdict"] == "unverified":
        assert "unresolved_condition" in _kinds(rec)
        assert any("b + 7" in b["where"] for b in rec["coverage_gate"]["blockers"])
        assert "NOT evidence of equivalence" in rec["detail"]


def test_never_true_condition_is_never_same():
    # a wrong edit (differs on 'AB12') that main calls equivalent: the changed regex is never true on any input
    rec = _gate("select id from t where regexp_matches(code, '^[A-Z]{2}[0-9]{3}$')",
                "select id from t where regexp_matches(code, '^[A-Z]{2}[0-9]{2,3}$')")
    assert rec["verdict"] != "equivalent"
    if rec["verdict"] == "unverified":
        assert "coverage_gap" in _kinds(rec)


def test_different_is_never_changed():
    rec = _gate("select id from t where code like 'AB-%-X'", "select id from t where code like 'AB-%'")
    assert rec["verdict"] == "different"


def test_changed_lossy_dialect_construct_blocks():
    # the division changed, and transfer.py says DuckDB runs Snowflake division differently (zero divisor)
    rec = _gate("select id, v / 2 as h from t", "select id, v / 2.0 as h from t", dialect="snowflake")
    assert rec["verdict"] == "unverified"
    assert "dialect" in _kinds(rec)


def test_unchanged_lossy_dialect_construct_does_not_block():
    rec = _gate("select id, v / 2 as h from t where id > 0", "select id, v / 2 as h from t where id >= 1",
                dialect="snowflake")
    assert "dialect" not in _kinds(rec)


def test_blocker_shape():
    # (inputs that move columns together now show `a < b + 7` -> `a <= b + 7` as different, so this uses a dialect blocker)
    rec = _gate("select id, v / 2 as h from t", "select id, v / 2.0 as h from t", dialect="snowflake")
    assert rec["verdict"] == "unverified" and rec["coverage_gate"]["blockers"]
    for b in rec["coverage_gate"]["blockers"]:
        assert set(b) >= {"kind", "where", "reason"}
        assert b["kind"] in {"coverage_gap", "unresolved_condition", "changed_part", "dialect", "not_analysed"}


def _cli(tmp_path, old, new, *extra):
    (tmp_path / "s.sql").write_text("create table t (id integer, a integer, b integer, v integer, code text);\n")
    (tmp_path / "o.sql").write_text(old)
    (tmp_path / "n.sql").write_text(new)
    return subprocess.run([sys.executable, "-m", "fixwitness", "sql-equiv", str(tmp_path / "o.sql"), str(tmp_path / "n.sql"),
                           "--schema", str(tmp_path / "s.sql"), "--max-cases", str(N), *extra],
                          capture_output=True, text=True, timeout=600)


def test_cli_flag(tmp_path):
    ok = _cli(tmp_path, "select id from t where v > 0", "select id from t where v >= 1", "--require-coverage")
    assert ok.returncode == 0, ok.stdout + ok.stderr
    gated = _cli(tmp_path, "select id from t where regexp_matches(code, '^[A-Z]{2}[0-9]{3}$')",
                 "select id from t where regexp_matches(code, '^[A-Z]{2}[0-9]{2,3}$')", "--require-coverage")
    assert gated.returncode in (1, 2), gated.stdout + gated.stderr   # 1 if it finds the difference, 2 if unverified
    assert "EQUIVALENT" not in gated.stdout.upper().split("\n")[0]


def test_dbt_impact_accepts_flag():
    from fixwitness import dbtimpact
    import inspect
    src = inspect.getsource(dbtimpact)
    assert "--require-coverage" in src and "require_coverage" in src
