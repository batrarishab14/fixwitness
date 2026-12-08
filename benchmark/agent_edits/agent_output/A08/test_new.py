import datetime
import os

import duckdb

HERE = os.path.dirname(__file__)


def _read(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return f.read()


def _con():
    con = duckdb.connect()
    con.execute(_read("schema.sql"))
    return con


def _run(con):
    return sorted(con.execute(_read("new.sql")).fetchall(), key=repr)


def test_latest_row_per_key():
    con = _con()
    con.execute("""insert into t values
        (1,'2026-01-01 00:00:00','old'),
        (1,'2026-01-03 00:00:00','new'),
        (1,'2026-01-02 00:00:00','mid'),
        (2,'2026-01-05 00:00:00','only')""")
    assert _run(con) == sorted(
        [
            (1, datetime.datetime(2026, 1, 3), 'new'),
            (2, datetime.datetime(2026, 1, 5), 'only'),
        ],
        key=repr,
    )


def test_single_row_per_key_survives():
    con = _con()
    con.execute("""insert into t values
        (7,'2026-02-01 00:00:00','a'),
        (8,'2026-02-01 00:00:00','b')""")
    assert _run(con) == sorted(
        [
            (7, datetime.datetime(2026, 2, 1), 'a'),
            (8, datetime.datetime(2026, 2, 1), 'b'),
        ],
        key=repr,
    )


def test_empty_table():
    con = _con()
    assert _run(con) == []
