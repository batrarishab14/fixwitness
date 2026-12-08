import datetime as dt
from pathlib import Path

import duckdb
import pytest

HERE = Path(__file__).resolve().parent
OLD_TS = dt.datetime(2000, 1, 1)


def ago(days):
    return dt.datetime.now() - dt.timedelta(days=days)


ROWS = [
    (1, OLD_TS, "p", "east"),          # stale region: max is old
    (2, ago(0), "q", "west"),          # fresh region
    (3, None, "r", "north"),           # only null timestamps -> included
    (4, ago(2), "s", "south"),         # 2 days old -> stale
    (5, ago(0), "t", "south"),         # south has one fresh row -> not stale
]


@pytest.fixture
def con():
    c = duckdb.connect()
    c.execute((HERE / "schema.sql").read_text())
    c.executemany("insert into events values (?,?,?,?)", ROWS)
    yield c
    c.close()


def run(con, name):
    return con.execute((HERE / name).read_text()).fetchall()


def test_stale_and_null_regions_only(con):
    regions = sorted(r[0] for r in run(con, "new.sql"))
    assert regions == ["east", "north"]


def test_most_recent_values(con):
    got = {r[0]: r for r in run(con, "new.sql")}
    assert got["east"][1] == OLD_TS
    assert got["north"][1] is None


def test_threshold_is_one_day_ago(con):
    for _, _, threshold in run(con, "new.sql"):
        expected = dt.datetime.now() - dt.timedelta(days=1)
        assert abs((threshold - expected).total_seconds()) < 600


def test_matches_old_region_set(con):
    old = sorted(r[0] for r in run(con, "old.sql"))
    new = sorted(r[0] for r in run(con, "new.sql"))
    assert new == old


def test_single_statement():
    sql = (HERE / "new.sql").read_text().strip().rstrip(";")
    assert ";" not in sql
