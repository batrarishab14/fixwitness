"""Date coverage in the SQL equivalence generator ."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fixwitness import sqlequiv as q  # noqa: E402

try:
    import sqlglot  # noqa: F401
    import duckdb  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

T = {"t": {"d": "date", "amt": "number"}}


def verdict(old, new, schema=T):
    return q.check_equivalence(old, new, schema)["verdict"]


class DatePool(unittest.TestCase):
    def test_pool_has_every_month_and_weekday(self):
        from datetime import date
        ds = [date.fromisoformat(v) for v in q._POOLS["date"] if v]
        self.assertEqual({d.month for d in ds}, set(range(1, 13)))
        self.assertEqual({d.isoweekday() for d in ds}, set(range(1, 8)))

    def test_harvest_adds_neighbours_of_query_dates(self):
        self.assertEqual(q.harvest_dates("where d <= '2024-03-15'"), ["2024-03-15", "2024-03-14", "2024-03-16"])
        self.assertEqual(q.harvest_dates("where d = '2024-13-45'"), [])


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class DateBugsCaught(unittest.TestCase):
    def test_sunday_only_difference(self):  # case 15: DAYOFWEEK Sunday 0 vs 7
        self.assertEqual(verdict("select dayofweek(d) as w from t", "select isodow(d) as w from t"), "different")
        self.assertEqual(verdict("select dayofweek(d) as w from t", "select isodow(d) % 7 as w from t"), "equivalent")

    def test_july_only_difference(self):  # case 8: a quarter boundary that is wrong in one month
        new = ("select case when month(d) between 1 and 3 then 1 when month(d) between 4 and 7 then 2 "
               "when month(d) between 8 and 9 then 3 when month(d) between 10 and 12 then 4 end as q from t")
        self.assertEqual(verdict("select quarter(d) as q from t", new), "different")

    def test_boundary_day_from_query_literal(self):  # case 5 and the BETWEEN probe
        self.assertEqual(verdict("select id from t where d between '2024-03-10' and '2024-03-20'".replace("id", "amt"),
                                 "select amt from t where d >= '2024-03-10' and d < '2024-03-20'"), "different")
        self.assertEqual(verdict("select amt from t where d between '2024-03-10' and '2024-03-20'",
                                 "select amt from t where d >= '2024-03-10' and d <= '2024-03-20'"), "equivalent")


if __name__ == "__main__":
    unittest.main()


def test_harvest_dates_keeps_open_ended_sentinels_without_overflow():
    # 9999-12-31 and 0001-01-01 are common "no end date" sentinels in real dbt projects;
    # the day after / before them does not exist and used to crash sql-equiv with OverflowError
    from fixwitness.sqlequiv import harvest_dates
    got = harvest_dates("select * from t where d <= date '9999-12-31' and d >= '0001-01-01'")
    assert "9999-12-31" in got and "9999-12-30" in got
    assert "0001-01-01" in got and "0001-01-02" in got


def test_sql_equiv_runs_with_9999_sentinel_on_timestamp_column():
    if not HAVE:
        return
    old = "select id from t where ts <= timestamp '9999-12-31 00:00:00'"
    new = "select id from t where ts <= timestamp '9999-12-31 23:59:59'"
    rec = q.check_equivalence(old, new, {"t": {"id": "integer", "ts": "timestamp"}}, "duckdb", "duckdb", 40, 1)
    assert rec["verdict"] == "different"  # 9999-12-31 12:00 separates them; it used to crash
