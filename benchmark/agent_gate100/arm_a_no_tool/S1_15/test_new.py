from pathlib import Path

import duckdb
import pytest

HERE = Path(__file__).resolve().parent

ROWS = [
    (1, 20, 50, 1000),
    (2, 21, 40, 1010),
    (3, 22, 45, 990),
]
ROWS_WITH_NULLS = [
    (1, 20, 50, 1000),
    (2, None, 40, 1010),
    (3, 22, None, 990),
]


def make(rows):
    c = duckdb.connect()
    c.execute((HERE / "schema.sql").read_text())
    c.executemany("insert into readings values (?,?,?,?)", rows)
    return c


@pytest.fixture
def con():
    c = make(ROWS)
    yield c
    c.close()


def run(con, name):
    return con.execute((HERE / name).read_text()).fetchall()


def test_one_row_per_id_metric_pair(con):
    got = run(con, "new.sql")
    assert len(got) == 9
    assert len({(r[0], r[1]) for r in got}) == 9


def test_values_are_text(con):
    got = {(r[0], r[1]): r[2] for r in run(con, "new.sql")}
    assert got[(1, "temp")] == "20"
    assert got[(1, "humidity")] == "50"
    assert got[(1, "pressure")] == "1000"


def test_matches_old_union_all(con):
    old = sorted(run(con, "old.sql"), key=repr)
    new = sorted(run(con, "new.sql"), key=repr)
    assert new == old


def test_metric_names(con):
    assert {r[1] for r in run(con, "new.sql")} == {"temp", "humidity", "pressure"}


def test_null_readings_are_dropped_by_unpivot():
    # Known difference: UNPIVOT excludes NULL values by default in this DuckDB
    # version, while the original UNION ALL kept them as NULL-valued rows.
    c = make(ROWS_WITH_NULLS)
    new = run(c, "new.sql")
    old = run(c, "old.sql")
    assert len(old) == 9
    assert len(new) == 7
    assert (2, "temp") not in {(r[0], r[1]) for r in new}
    assert (2, "temp", None) in old
    c.close()


def test_metric_names(con):
    assert {r[1] for r in run(con, "new.sql")} == {"temp", "humidity", "pressure"}


def test_single_statement():
    sql = (HERE / "new.sql").read_text().strip().rstrip(";")
    assert ";" not in sql
