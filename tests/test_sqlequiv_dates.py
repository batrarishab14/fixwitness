"""Date coverage in the SQL equivalence generator (cases M05, M08, M15 of the market-pain study)."""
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
