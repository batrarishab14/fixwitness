"""Per-model time limit: a check that runs too long stops with verdict `unverified` and a plain reason,
instead of hanging (seen on large dbt_quickbooks and dbt_netsuite models). Off by default."""
import pytest

pytest.importorskip("sqlglot")

import time

from fixwitness import sqlequiv

SCHEMA = sqlequiv.parse_schema("CREATE TABLE t (a INTEGER);")


def _slow(monkeypatch, seconds):
    real = sqlequiv._check_equivalence_unlimited

    def slow(*args):
        time.sleep(seconds)
        return real(*args)
    monkeypatch.setattr(sqlequiv, "_check_equivalence_unlimited", slow)


def test_limit_reached_gives_unverified_with_reason(monkeypatch):
    _slow(monkeypatch, 5)
    t0 = time.monotonic()
    rec = sqlequiv.check_equivalence("select a from t", "select a from t", SCHEMA, max_inputs=5, time_limit=0.3)
    assert time.monotonic() - t0 < 3
    assert rec["verdict"] == "unverified"
    assert rec["time_limit_reached"] is True
    assert "time limit of 0.3 seconds" in rec["detail"] and "NOT evidence" in rec["detail"]


def test_env_var_sets_the_limit(monkeypatch):
    _slow(monkeypatch, 5)
    monkeypatch.setenv("FIXWITNESS_MODEL_TIME_LIMIT", "0.3")
    rec = sqlequiv.check_equivalence("select a from t", "select a from t", SCHEMA, max_inputs=5)
    assert rec["verdict"] == "unverified" and rec["time_limit_reached"]


def test_generous_limit_keeps_the_real_verdict(monkeypatch):
    monkeypatch.delenv("FIXWITNESS_MODEL_TIME_LIMIT", raising=False)
    same = sqlequiv.check_equivalence("select a from t", "select a from t", SCHEMA, max_inputs=20, time_limit=120)
    diff = sqlequiv.check_equivalence("select a from t", "select a + 1 as a from t", SCHEMA, max_inputs=20, time_limit=120)
    assert same["verdict"] == "equivalent" and "time_limit_reached" not in same
    assert diff["verdict"] == "different"


def test_no_limit_by_default(monkeypatch):
    monkeypatch.delenv("FIXWITNESS_MODEL_TIME_LIMIT", raising=False)
    assert sqlequiv._time_limit(None) is None
    assert sqlequiv._time_limit(0) is None
    monkeypatch.setenv("FIXWITNESS_MODEL_TIME_LIMIT", "nonsense")
    assert sqlequiv._time_limit(None) is None
