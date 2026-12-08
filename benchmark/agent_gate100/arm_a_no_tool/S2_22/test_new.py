import pathlib
from collections import Counter

import duckdb

HERE = pathlib.Path(__file__).resolve().parent
SCHEMA = (HERE / "schema.sql").read_text()

# customer 1 has no ties; customer 2 has a tie at the cutoff; customer 3 has 2 rows
ROWS = [
    (1, 1, 50.0),
    (2, 1, 40.0),
    (3, 1, 30.0),
    (4, 1, 20.0),
    (5, 1, 10.0),
    (6, 2, 9.0),
    (7, 2, 9.0),
    (8, 2, 9.0),
    (9, 2, 9.0),
    (10, 3, 1.0),
    (11, 3, None),
]


def run(sql_name):
    con = duckdb.connect()
    con.execute(SCHEMA)
    con.executemany("insert into orders (order_id, customer_id, amount) values (?, ?, ?)", ROWS)
    return con.execute((HERE / sql_name).read_text()).fetchall()


def test_single_statement():
    con = duckdb.connect()
    assert len(con.extract_statements((HERE / "new.sql").read_text())) == 1


def test_matches_old_on_distinct_amounts():
    rows = [(1, 1, 50.0), (2, 1, 40.0), (3, 1, 30.0), (4, 1, 20.0), (5, 2, 9.5), (6, 2, 8.0)]
    con = duckdb.connect()
    con.execute(SCHEMA)
    con.executemany("insert into orders (order_id, customer_id, amount) values (?, ?, ?)", rows)
    new = con.execute((HERE / "new.sql").read_text()).fetchall()
    old = con.execute((HERE / "old.sql").read_text()).fetchall()
    assert sorted(new) == sorted(old)


def test_at_most_three_per_customer():
    rows = run("new.sql")
    counts = Counter(r[1] for r in rows)
    assert counts[1] == 3
    assert counts[2] == 3
    assert counts[3] == 2


def test_top_amounts_are_the_largest():
    rows = run("new.sql")
    c1 = sorted((r[2] for r in rows if r[1] == 1), reverse=True)
    assert c1 == [50.0, 40.0, 30.0]
    c3 = [r[2] for r in rows if r[1] == 3]
    assert len(c3) == 2 and 1.0 in c3 and None in c3


def test_rows_come_from_orders():
    rows = run("new.sql")
    assert all(len(r) == 3 for r in rows)
    ids = [r[0] for r in rows]
    assert len(ids) == len(set(ids))
