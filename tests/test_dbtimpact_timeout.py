"""dbt-impact per-model time limit: a model whose check runs past its limit is UNVERIFIED with reason_code TIMEOUT,
the rest of the run goes on, and the default is 300 seconds per model (0 turns the limit off)."""

import pytest

pytest.importorskip("sqlglot")

import time
import unittest
from unittest import mock

try:
    import duckdb  # noqa: F401
    import sqlglot  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

from fixwitness import dbtimpact, sqlequiv
from test_dbtimpact import EV, M, MART, STG0, STG1, _manifest


def _slow(seconds):
    real = sqlequiv._check_equivalence_unlimited

    def slow(*args):
        time.sleep(seconds)   # stands in for an engine run that does not finish in time
        return real(*args)
    return slow


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class TestDbtImpactModelTimeout(unittest.TestCase):
    def _models(self):
        m0 = _manifest({"stg_events": M(STG0, ["events"]), "fct": M(MART, ["stg_events"])}, EV)
        m1 = _manifest({"stg_events": M(STG1, ["events"]), "fct": M(MART, ["stg_events"])}, EV)
        return m0, m1

    def test_default_is_300_seconds_per_model(self):
        self.assertEqual(dbtimpact.DEFAULT_MODEL_TIMEOUT, 300.0)

    def test_slow_model_is_timeout_not_a_verdict(self):
        m0, m1 = self._models()
        with mock.patch.object(sqlequiv, "_check_equivalence_unlimited", _slow(8)):
            started = time.monotonic()
            res = dbtimpact.dbt_impact(m0, m1, dialect="duckdb", model_timeout=1)
            elapsed = time.monotonic() - started
        self.assertLess(elapsed, 7, "the run should stop waiting at the 1 second limit, not at the 8 second check")
        rows = {r["model"]: r for r in res["models"]}
        self.assertEqual(rows["stg_events"]["status"], "UNVERIFIED")
        self.assertEqual(rows["stg_events"]["reason_code"], "TIMEOUT")
        self.assertIn("time limit", rows["stg_events"]["reason"])
        self.assertNotIn("DIFFERS", {r["status"] for r in res["models"]})
        self.assertEqual(res["status"], "UNVERIFIED")

    def test_zero_means_no_limit(self):
        m0, m1 = self._models()
        res = dbtimpact.dbt_impact(m0, m1, dialect="duckdb", model_timeout=0)
        rows = {r["model"]: r for r in res["models"]}
        self.assertNotEqual(rows["stg_events"].get("reason_code"), "TIMEOUT")
        self.assertIn(rows["stg_events"]["status"], ("SAME", "DIFFERS", "UNVERIFIED"))


if __name__ == "__main__":
    unittest.main()


def test_an_abandoned_check_stops_running(monkeypatch):
    """At the time limit the check's thread ends at its next query instead of taking CPU and memory from later checks."""
    import time
    from fixwitness import sqlequiv
    real = sqlequiv._run
    calls = []

    def slow(*a, **kw):
        out = real(*a, **kw)
        calls.append(1)
        time.sleep(0.2)
        return out
    monkeypatch.setattr(sqlequiv, "_run", slow)
    rec = sqlequiv.check_equivalence("select a + 1 as b from t", "select 1 + a as b from t", {"t": {"a": "integer"}}, prove=False, time_limit=0.6)
    assert rec["time_limit_reached"]
    time.sleep(1.5)
    n = len(calls)
    time.sleep(0.8)
    assert len(calls) == n
