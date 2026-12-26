"""A check given up at its time limit must stop: left running, it holds memory and slows every later model."""
import threading
import time

from fixwitness import sqlequiv


def test_abandoned_check_stops(monkeypatch):
    def spin(*args):
        while True:
            time.sleep(0.01)

    monkeypatch.setattr(sqlequiv, "_check_equivalence_unlimited", spin)
    before = set(threading.enumerate())   # other tests may have left sleeping checks behind
    rec = sqlequiv.check_equivalence("select 1", "select 2", {}, time_limit=0.2)
    assert rec["time_limit_reached"] is True
    assert not [t for t in threading.enumerate() if t not in before and t.name == "fixwitness-check" and t.is_alive()]
