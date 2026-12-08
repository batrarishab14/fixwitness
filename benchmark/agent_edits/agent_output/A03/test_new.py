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


def test_distinct_pairs_ignore_timestamp():
    con = _con()
    con.execute("""insert into events values
        (1,'click','2026-01-01 00:00:00'),
        (1,'click','2026-01-02 00:00:00'),
        (1,'view','2026-01-01 00:00:00'),
        (2,'click','2026-01-01 00:00:00')""")
    assert _run(con) == sorted([(1, 'click'), (1, 'view'), (2, 'click')], key=repr)


def test_null_values_are_grouped_like_original():
    con = _con()
    con.execute("""insert into events values
        (NULL,NULL,'2026-01-01 00:00:00'),
        (NULL,NULL,'2026-01-02 00:00:00')""")
    assert _run(con) == [(None, None)]


def test_empty_table_returns_nothing():
    con = _con()
    assert _run(con) == []
