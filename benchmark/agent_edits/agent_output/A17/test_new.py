import datetime
import os

import duckdb

HERE = os.path.dirname(__file__)


def _key(row):
    return tuple((v is None, "" if v is None else v) for v in row)


def _run(fixture_sql):
    con = duckdb.connect()
    with open(os.path.join(HERE, "schema.sql")) as f:
        con.execute(f.read())
    if fixture_sql.strip():
        con.execute(fixture_sql)
    with open(os.path.join(HERE, "new.sql")) as f:
        rows = con.execute(f.read()).fetchall()
    con.close()
    return sorted(rows, key=_key)


def test_groups_timestamps_by_calendar_date():
    rows = _run(
        "insert into t values "
        "('2024-01-01 08:00:00', 1), "
        "('2024-01-01 23:59:59', 2), "
        "('2024-01-02 00:00:00', NULL)"
    )
    assert rows == sorted(
        [
            (datetime.date(2024, 1, 1), 2, 3),
            (datetime.date(2024, 1, 2), 1, None),
        ],
        key=_key,
    )


def test_empty_table_returns_no_groups():
    assert _run("") == []
