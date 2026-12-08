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


def test_rows_at_region_max():
    con = _con()
    con.execute("insert into sales values ('n',5),('n',9),('n',3),('s',7),('s',2)")
    assert _run(con) == sorted([('n', 9), ('s', 7)], key=repr)


def test_ties_at_max_are_all_returned():
    con = _con()
    con.execute("insert into sales values ('n',9),('n',9),('n',4)")
    assert _run(con) == [('n', 9), ('n', 9)]


def test_null_amounts_and_null_region_are_skipped():
    con = _con()
    con.execute("insert into sales values ('n',NULL),('n',4),(NULL,8)")
    assert _run(con) == [('n', 4)]
