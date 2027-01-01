"""Identical-after-parse fast path (found by comparing with provensql, which proves these in milliseconds)."""
import pytest
from fixwitness import sqlequiv

SCHEMA = {"t": {"a": "integer", "b": "text"}}


@pytest.mark.needs("duckdb", "sqlglot")
def test_cosmetic_change_is_proven_without_inputs():
    r = sqlequiv.check_equivalence("SELECT a FROM t WHERE a > 1", "select a -- keep\n  from t\n where a > 1", SCHEMA)
    assert r["verdict"] == "equivalent" and r["inputs_run"] == 0 and r["static"]
    assert "cannot differ" in sqlequiv.render(r)
    ok, _ = sqlequiv.replay_proof(r)
    assert ok


@pytest.mark.needs("duckdb", "sqlglot")
def test_real_change_still_runs_inputs():
    r = sqlequiv.check_equivalence("select a from t where a > 1", "select a from t where a >= 1", SCHEMA)
    assert r["verdict"] == "different" and not r.get("static")


@pytest.mark.needs("sqlglot")
def test_same_text_in_two_dialects_is_not_shortcut():
    q = "select b from t order by a desc"
    r = sqlequiv.check_equivalence(q, q, SCHEMA, "snowflake", "trino")
    assert not r.get("static")


@pytest.mark.needs("sqlglot")
def test_unparseable_falls_back_to_full_check():
    r = sqlequiv.check_equivalence("select a from t", "select a from t where", SCHEMA)
    assert not r.get("static")
