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
    return sorted(con.execute(_read("new.sql")).fetchall())


def test_prefers_a_then_b_then_zero():
    con = _con()
    con.execute("insert into t values (1,2),(NULL,5),(NULL,NULL),(7,NULL)")
    assert _run(con) == sorted([(1,), (5,), (0,), (7,)])


def test_a_zero_is_kept():
    con = _con()
    con.execute("insert into t values (0,9)")
    assert _run(con) == [(0,)]


def test_empty_table():
    con = _con()
    assert _run(con) == []
