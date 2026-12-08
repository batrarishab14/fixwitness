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


def test_cancelled_excluded_and_threshold_applied():
    con = _con()
    con.execute("""insert into orders values
        (1,'a',60,'open'),
        (2,'a',50,'shipped'),
        (3,'a',999,'cancelled'),
        (4,'b',100,'open'),
        (5,'c',70,'cancelled'),
        (6,'c',40,'open')""")
    # a: 60+50=110 > 100 ; b: 100 not > 100 ; c: only 40 counted
    assert _run(con) == [('a', 110.0, 2)]


def test_null_status_rows_are_dropped():
    con = _con()
    con.execute("insert into orders values (1,'a',200,NULL),(2,'a',10,'open')")
    assert _run(con) == []


def test_count_includes_rows_with_null_amount():
    con = _con()
    con.execute("insert into orders values (1,'a',NULL,'open'),(2,'a',150,'open')")
    assert _run(con) == [('a', 150.0, 2)]
