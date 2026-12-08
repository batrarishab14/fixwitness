import pathlib

import duckdb

HERE = pathlib.Path(__file__).resolve().parent
SCHEMA = (HERE / "schema.sql").read_text()


def run(sql_name, order_ids):
    con = duckdb.connect()
    con.execute(SCHEMA)
    if order_ids:
        con.executemany(
            "insert into orders (order_id) values (?)", [(i,) for i in order_ids]
        )
    return con.execute((HERE / sql_name).read_text()).fetchall()


def test_single_statement():
    con = duckdb.connect()
    assert len(con.extract_statements((HERE / "new.sql").read_text())) == 1


def test_gaps_found():
    rows = run("new.sql", [1, 2, 4, 5, 7])
    assert sorted(rows) == [(4, 2), (7, 5)]


def test_no_gaps_returns_nothing():
    assert run("new.sql", [1, 2, 3, 4]) == []


def test_unsorted_input_and_single_row():
    assert sorted(run("new.sql", [9, 3, 4, 1])) == [(3, 1), (9, 4)]
    assert run("new.sql", [42]) == []


def test_matches_old_on_various_inputs():
    cases = [
        [],
        [1],
        [1, 2, 3],
        [1, 3, 5, 6, 10],
        list(range(1, 50, 3)),
        [100, 1, 50, 2, 51],
    ]
    for ids in cases:
        assert sorted(run("new.sql", ids)) == sorted(run("old.sql", ids)), ids
