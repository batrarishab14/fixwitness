"""Cross-dialect pairs for `fixwitness equiv`: what is checked as equivalent, what is caught, what is a known blind spot."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fixwitness import sqlequiv as q  # noqa: E402

try:
    import sqlglot  # noqa: F401
    import duckdb  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

SCHEMA = '{"t": {"k": "int", "v": "float", "s": "str", "d": "date"}}'
# (old dialect, new dialect, old sql, new sql, expected verdict)
EQUIVALENT = [
    ("snowflake", "bigquery", "SELECT IFF(v>0,'p','n') x, ZEROIFNULL(v) y FROM t", "SELECT IF(v>0,'p','n') x, IFNULL(v,0) y FROM t"),
    ("snowflake", "spark", "SELECT NVL(s,'z') x, LEN(s) l FROM t", "SELECT COALESCE(s,'z') x, LENGTH(s) l FROM t"),
    ("postgres", "bigquery", "SELECT s::text x, COALESCE(v,0) y FROM t", "SELECT CAST(s AS STRING) x, COALESCE(v,0) y FROM t"),
    ("snowflake", "bigquery", "SELECT DATEADD(day,1,d) x FROM t", "SELECT DATE_ADD(d, INTERVAL 1 DAY) x FROM t"),
    ("snowflake", "spark", "SELECT k, LISTAGG(s,',') x FROM t GROUP BY k", "SELECT k, ARRAY_JOIN(COLLECT_LIST(s),',') x FROM t GROUP BY k"),
    ("bigquery", "snowflake", "SELECT SAFE_DIVIDE(v,k) x FROM t", "SELECT v/NULLIF(k,0) x FROM t"),
]
DIFFERENT = [
    # RANK is not ROW_NUMBER when values tie
    ("snowflake", "bigquery", "SELECT k, ROW_NUMBER() OVER (PARTITION BY k ORDER BY v) r FROM t",
     "SELECT k, RANK() OVER (PARTITION BY k ORDER BY v) r FROM t"),
    # NULL ordering: T-SQL sorts NULLs first, Postgres last, so TOP 3 and LIMIT 3 pick different rows
    ("tsql", "postgres", "SELECT TOP 3 k FROM t ORDER BY k", "SELECT k FROM t ORDER BY k LIMIT 3"),
]


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class DialectPairs(unittest.TestCase):
    def setUp(self):
        self.schema = q.parse_schema(SCHEMA)

    def test_equivalent_pairs_pass(self):
        for od, nd, a, b in EQUIVALENT:
            with self.subTest(a=a):
                self.assertEqual(q.check_equivalence(a, b, self.schema, od, nd, 60)["verdict"], "equivalent")

    def test_different_pairs_are_caught(self):
        for od, nd, a, b in DIFFERENT:
            with self.subTest(a=a):
                self.assertEqual(q.check_equivalence(a, b, self.schema, od, nd, 60)["verdict"], "different")

    def test_known_blind_spot_integer_division(self):
        """Postgres `k/2` is integer division, Spark's is not. Both run as DuckDB SQL here, so this is NOT seen.
        If this starts to fail, the blind spot was closed: move the pair to DIFFERENT and update docs/EQUIV_SQL.md."""
        r = q.check_equivalence("SELECT k/2 x FROM t", "SELECT k/2 x FROM t", self.schema, "postgres", "spark", 60)
        self.assertEqual(r["verdict"], "equivalent")


if __name__ == "__main__":
    unittest.main()
