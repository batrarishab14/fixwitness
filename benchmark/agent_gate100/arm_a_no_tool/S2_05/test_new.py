import pathlib

import duckdb

HERE = pathlib.Path(__file__).parent

FIXTURES = {
    "empty": [],
    "recent": ["(1, current_date - 1)"],
    "old": ["(1, current_date - 30)", "(2, current_date - 10)"],
    "boundary": ["(1, current_date - 7)"],
    "null_dates": ["(1, NULL)"],
    "mixed": ["(1, NULL)", "(2, current_date - 20)", "(3, current_date - 2)"],
}


def run_with(sql_name, values):
    con = duckdb.connect()
    con.execute((HERE / "schema.sql").read_text())
    if values:
        con.execute(
            "insert into orders (order_id, order_date) values " + ", ".join(values)
        )
    return con.execute((HERE / sql_name).read_text()).fetchall()


def test_no_rows_when_empty():
    assert run_with("new.sql", FIXTURES["empty"]) == []


def test_no_rows_when_latest_order_is_recent():
    assert run_with("new.sql", FIXTURES["recent"]) == []


def test_no_rows_at_boundary():
    assert run_with("new.sql", FIXTURES["boundary"]) == []


def test_no_rows_when_only_null_dates():
    assert run_with("new.sql", FIXTURES["null_dates"]) == []


def test_returns_latest_date_and_cutoff_when_stale():
    rows = run_with("new.sql", FIXTURES["old"])
    assert len(rows) == 1
    most_recent, cutoff = rows[0]
    con = duckdb.connect()
    assert most_recent == con.execute("select current_date - 10").fetchone()[0]
    assert cutoff == con.execute("select current_date - interval 7 day").fetchone()[0]


def test_matches_old_query_on_all_fixtures():
    for name, values in FIXTURES.items():
        assert run_with("new.sql", values) == run_with("old.sql", values), name
