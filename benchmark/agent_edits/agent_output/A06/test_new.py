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


def test_grade_boundaries():
    con = _con()
    con.execute("insert into t values (100),(90),(89),(80),(79),(70),(69),(0)")
    assert _run(con) == sorted(
        [('A',), ('A',), ('B',), ('B',), ('C',), ('C',), ('F',), ('F',)]
    )


def test_null_and_negative_scores_are_f():
    con = _con()
    con.execute("insert into t values (NULL),(-5),(-15)")
    assert _run(con) == [('F',), ('F',), ('F',)]


def test_typical_mix():
    con = _con()
    con.execute("insert into t values (95),(85),(75),(65)")
    assert _run(con) == sorted([('A',), ('B',), ('C',), ('F',)])
