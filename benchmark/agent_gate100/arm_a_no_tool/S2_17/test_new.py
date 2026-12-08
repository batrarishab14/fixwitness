import pathlib

import duckdb

HERE = pathlib.Path(__file__).resolve().parent
SCHEMA = (HERE / "schema.sql").read_text()


def run(sql_name, rows):
    con = duckdb.connect()
    con.execute(SCHEMA)
    if rows:
        con.executemany("insert into r values (?, ?, ?)", rows)
    return con.execute((HERE / sql_name).read_text()).fetchall()


def key(rows):
    return sorted(rows, key=str)


def test_single_statement():
    con = duckdb.connect()
    assert len(con.extract_statements((HERE / "new.sql").read_text())) == 1


CASES = {
    "non_overlapping": [
        (1, "2024-01-01", "2024-01-10"),
        (1, "2024-01-10", "2024-01-20"),
        (1, "2024-02-01", "2024-02-05"),
    ],
    "overlapping": [
        (1, "2024-01-01", "2024-01-15"),
        (1, "2024-01-10", "2024-01-20"),
    ],
    "inverted_bounds": [
        (1, "2024-03-10", "2024-03-01"),
        (1, "2024-04-01", "2024-04-05"),
    ],
    "null_bounds": [
        (1, None, "2024-01-05"),
        (1, "2024-01-02", None),
        (1, "2024-01-06", "2024-01-08"),
        (2, None, None),
    ],
    "multi_customer_and_single_rows": [
        (1, "2024-01-01", "2024-01-02"),
        (2, "2024-05-01", "2024-05-03"),
        (2, "2024-05-03", "2024-05-04"),
        (3, "2024-06-01", "2024-06-01"),
        (3, "2024-06-01", "2024-06-01"),
    ],
    "empty": [],
}


def test_matches_old_on_all_cases():
    for name, rows in CASES.items():
        new = key(run("new.sql", rows))
        old = key(run("old.sql", rows))
        assert new == old, name


def test_known_violation():
    rows = run("new.sql", CASES["overlapping"])
    # The first interval ends after the second one starts, so only it is flagged.
    assert len(rows) == 1
    assert str(rows[0][1]) == "2024-01-01"
    assert str(rows[0][2]) == "2024-01-15"
