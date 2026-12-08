"""Migration mode: real DuckDB and SQLite always; Postgres only where a server can be started (skipped otherwise)."""
import unittest

try:
    import duckdb  # noqa: F401
    HAVE_DUCK = True
except ImportError:
    HAVE_DUCK = False

from fixwitness import migrate

SCHEMA = {"t": {"id": "integer", "a": "integer", "x": "number", "s": "text"}}


@unittest.skipUnless(HAVE_DUCK, "duckdb not installed")
class DuckVsSqlite(unittest.TestCase):
    def check(self, old, new, oe="sqlite", ne="duckdb", **kw):
        return migrate.check_migration(old, new, SCHEMA, oe, ne, max_inputs=60, **kw)

    def test_integer_division_differs(self):
        r = self.check("select id, a / 2 as r from t", "select id, a / 2 as r from t")
        self.assertEqual(r["verdict"], "different")
        self.assertEqual(r["category"], "integer vs decimal division")
        self.assertEqual((r["old"]["mode"], r["new"]["mode"]), ("executed", "executed"))

    def test_correct_port_is_equivalent(self):
        r = self.check("select id, a / 2 as r from t", "select id, a // 2 as r from t")
        self.assertEqual(r["verdict"], "equivalent", r)

    def test_new_side_error_is_a_finding(self):
        r = self.check("select id, ifnull(s, 'n') as r from t", "select id, nvl2x(s) as r from t")
        self.assertEqual(r["verdict"], "different")
        self.assertEqual(r["category"], "function or column not available")

    def test_old_side_error_is_error(self):
        r = self.check("select nonsense from t", "select id from t")
        self.assertEqual(r["verdict"], "error")

    def test_null_ordering(self):
        r = self.check("select id, x from t order by x, id", "select id, x from t order by x, id", ordered=True)
        self.assertEqual(r["verdict"], "different")
        self.assertEqual(r["category"], "NULL ordering")

    def test_simulated_side_is_labelled(self):
        r = self.check("select id from t", "select id from t", "snowflake", "duckdb")
        self.assertEqual(r["old"]["mode"], "simulated")
        self.assertIn("SIMULATED", r["verification"])

    def test_replay(self):
        r = self.check("select id, a / 2 as r from t", "select id, a / 2 as r from t")
        ok, msg = migrate.replay(r)
        self.assertTrue(ok, msg)


class PostgresPair(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (HAVE_DUCK and migrate.postgres_available()):
            raise unittest.SkipTest("no PostgreSQL server available")

    def test_postgres_vs_duckdb_integer_division(self):
        r = migrate.check_migration("select id, a / nullif(2,0) as r from t", "select id, a / nullif(2,0) as r from t",
                                    SCHEMA, "postgres", "duckdb", max_inputs=60)
        self.assertEqual(r["verdict"], "different")
        self.assertEqual(r["old"]["mode"], "executed")

    def test_postgres_descending_null_ordering(self):
        r = migrate.check_migration("select id, x from t order by x desc, id", "select id, x from t order by x desc, id",
                                    SCHEMA, "postgres", "duckdb", max_inputs=60, ordered=True)
        self.assertEqual(r["verdict"], "different")


if __name__ == "__main__":
    unittest.main()


class NumberAwareRowPairing(unittest.TestCase):
    def test_int_and_float_rows_pair_by_value(self):
        from fixwitness.equiv import Table, compare_tables
        a = Table(["k", "v"], [(None, 4.6e19), (None, 4611686018427387904)])
        b = Table(["k", "v"], [(None, 4.6e19), (None, 4.611686018427388e18)])
        self.assertEqual(compare_tables(a, b, False), [])
