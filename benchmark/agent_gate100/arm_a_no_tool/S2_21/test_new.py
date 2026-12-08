import pathlib

import duckdb

HERE = pathlib.Path(__file__).resolve().parent
SCHEMA = (HERE / "schema.sql").read_text()

ROWS = [
    (1, "a@x", "Alice", "us", "2024-01-01 00:00:00"),
    (2, None, None, None, None),
    (3, "", "", "", None),
    (4, "   ", "   ", "   ", None),
    (5, " b@x ", "  Bob  ", " de ", None),
    (6, None, "", "uk", None),
    (7, "c@x", None, "  ", None),
    (8, "", None, None, None),
    (9, "d@x", "  ", "fr", None),
]


def run(sql_name):
    con = duckdb.connect()
    con.execute(SCHEMA)
    con.executemany(
        "insert into customers (customer_id, email, name, country, created_at) "
        "values (?, ?, ?, ?, ?)",
        ROWS,
    )
    return con.execute((HERE / sql_name).read_text()).fetchall()


def test_single_statement():
    con = duckdb.connect()
    assert len(con.extract_statements((HERE / "new.sql").read_text())) == 1


def test_matches_old():
    assert sorted(run("new.sql"), key=str) == sorted(run("old.sql"), key=str)


def test_known_values():
    rows = {r[0]: r[1:] for r in run("new.sql")}
    assert rows[1] == ("a@x", "US", "Alice")
    assert rows[2] == ("unknown", "n/a", "anon")
    assert rows[3] == ("", "n/a", "")
    assert rows[5] == (" b@x ", " DE ", "Bob")  # country is upper()'d, not trimmed
    assert rows[6] == ("unknown", "UK", "")
    assert rows[7] == ("c@x", "n/a", "anon")
    assert rows[8] == ("", "n/a", "anon")
