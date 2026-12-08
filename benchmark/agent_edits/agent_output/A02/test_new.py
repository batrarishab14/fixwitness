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


def test_matching_and_missing_customers():
    con = _con()
    con.execute("insert into orders values (1,'a',10),(2,'b',20),(3,'zz',30)")
    con.execute("insert into customers values ('a','EU'),('b','US')")
    assert _run(con) == sorted([(1, 'EU'), (2, 'US'), (3, None)], key=repr)


def test_null_customer_gets_null_region():
    con = _con()
    con.execute("insert into orders values (1,NULL,10)")
    con.execute("insert into customers values (NULL,'EU'),('a','US')")
    assert _run(con) == [(1, None)]


def test_duplicate_orders_keep_one_row_each():
    con = _con()
    con.execute("insert into orders values (1,'a',10),(1,'a',10)")
    con.execute("insert into customers values ('a','EU')")
    assert _run(con) == [(1, 'EU'), (1, 'EU')]
