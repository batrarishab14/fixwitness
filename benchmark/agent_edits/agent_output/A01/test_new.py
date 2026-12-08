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


def test_excludes_blocked_and_null_customers():
    con = _con()
    con.execute("insert into orders values (1,'a',10),(2,'b',20),(3,NULL,30),(4,'c',40)")
    con.execute("insert into blocked values ('b')")
    assert _run(con) == [(1, 10.0), (4, 40.0)]


def test_nothing_returned_when_blocked_has_null():
    # NOT IN semantics: a NULL in the subquery makes every non-match unknown
    con = _con()
    con.execute("insert into orders values (1,'a',10),(2,'b',20)")
    con.execute("insert into blocked values ('b'), (NULL)")
    assert _run(con) == []


def test_empty_blocked_keeps_all_non_null_customers():
    con = _con()
    con.execute("insert into orders values (1,'a',10),(2,NULL,20)")
    assert _run(con) == [(1, 10.0)]
