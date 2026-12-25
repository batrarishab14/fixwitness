"""A check given up at its time limit keeps running in its thread; it must not share the next check's connection."""
import os
import time

import pytest

pytest.importorskip("psycopg")
URL = os.environ.get("FIXWITNESS_TEST_POSTGRES")
pytestmark = pytest.mark.skipif(not URL, reason="FIXWITNESS_TEST_POSTGRES is not set")

from fixwitness import pgrun, sqlequiv

SCHEMA = {"orders": {"id": "integer", "amount": "integer"}}


def test_abandoned_check_uses_its_own_connection_and_stops(monkeypatch):
    used, finished = [], []
    execute = pgrun.execute

    def slow(sql, schema, tables):
        used.append(pgrun._ACTIVE.get()["con"])
        time.sleep(0.2)
        try:
            return execute(sql, schema, tables)
        except RuntimeError as exc:
            finished.append(str(exc))
            raise

    with pgrun.engine(URL):
        shared = pgrun._ACTIVE.get()["con"]
        monkeypatch.setattr(pgrun, "execute", slow)
        rec = sqlequiv.check_equivalence("select id from orders", "select id from orders where amount > 0", SCHEMA,
                                         "postgres", "postgres", 50, 1337, prove=False, time_limit=0.1)
        monkeypatch.setattr(pgrun, "execute", execute)
        after = sqlequiv.check_equivalence("select id from orders", "select id from orders where amount > 0", SCHEMA,
                                           "postgres", "postgres", 50, 1337, prove=False)
        time.sleep(1)
    assert rec["time_limit_reached"]
    assert used and all(con is not shared for con in used)
    assert after["verdict"] == "different"
    assert finished and "time limit" in finished[0]
