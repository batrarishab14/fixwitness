"""--postgres-url: old and new run on a real Postgres server, as written (fixwitness.pgrun).

Needs a server: set FIXWITNESS_TEST_POSTGRES_URL=postgres://USER@HOST:PORT/DB (password in PGPASSWORD).
Skipped otherwise. The flag-off behaviour (decline) is tested without a server."""
import importlib.util
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
URL = os.environ.get("FIXWITNESS_TEST_POSTGRES_URL")
HAVE = all(importlib.util.find_spec(m) is not None for m in ("sqlglot", "duckdb", "psycopg"))
SCHEMA = {"tickets": {"agent_id": "integer", "resolved": "integer", "assigned": "integer"}}


def check(old, new, schema=SCHEMA, declared=None, url=URL):
    from fixwitness import pgrun, sqlequiv
    with pgrun.engine(url, declared):
        return sqlequiv.check_equivalence(old, new, schema, "postgres", "postgres", 120, 7)


@unittest.skipUnless(HAVE and URL, "needs psycopg and FIXWITNESS_TEST_POSTGRES_URL")
class OnPostgres(unittest.TestCase):
    def test_integer_division_is_postgres_integer_division(self):
        rec = check("SELECT agent_id, resolved::numeric / NULLIF(assigned, 0) AS r FROM tickets",
                    "SELECT agent_id, resolved / NULLIF(assigned, 0) AS r FROM tickets")
        self.assertEqual(rec["verdict"], "different")

    def test_same_query_written_two_ways_is_equivalent(self):
        rec = check("SELECT agent_id, resolved + 1 AS r FROM tickets WHERE assigned > 0",
                    "SELECT agent_id, 1 + resolved AS r FROM tickets WHERE NOT assigned <= 0")
        self.assertEqual(rec["verdict"], "equivalent")
        self.assertGreater(rec["inputs_run"], 0)

    def test_declared_numeric_scale_is_used(self):
        # numeric(10,2) stores 2 decimals, so rounding to 2 places changes nothing on the real table
        schema = {"items": {"id": "integer", "price": "number"}}
        declared = {"items": {"price": "numeric(10,2)"}}
        rec = check("SELECT id, price FROM items", "SELECT id, round(price, 2) AS price FROM items",
                    schema=schema, declared=declared)
        self.assertEqual(rec["verdict"], "equivalent")

    def test_nothing_is_left_behind(self):
        from fixwitness import pgrun
        check("SELECT agent_id FROM tickets", "SELECT agent_id FROM tickets WHERE TRUE")
        with pgrun.engine(URL):
            con = pgrun._ACTIVE.get()["con"]
            with con.cursor() as cur:
                cur.execute("SELECT count(*) FROM pg_tables WHERE tablename = 'tickets'")
                self.assertEqual(cur.fetchone()[0], 0)


class Off(unittest.TestCase):
    def test_not_active_without_the_engine_or_for_other_dialects(self):
        from fixwitness import pgrun
        self.assertFalse(pgrun.active("postgres"))
        self.assertTrue(pgrun.is_postgres("postgresql"))
        self.assertFalse(pgrun.is_postgres("duckdb"))

    def test_password_in_url_is_refused(self):
        from fixwitness import pgrun
        from fixwitness.warehouse import WarehouseError
        with self.assertRaises(WarehouseError):
            with pgrun.engine("postgres://u:secret@localhost:5432/db"):
                pass

    def test_declared_type_must_look_like_a_type(self):
        from fixwitness import pgrun
        tok = pgrun._ACTIVE.set({"con": None, "declared": {"t": {"a": "numeric(10,2)", "b": "int); drop table x; --"}}})
        try:
            self.assertEqual(pgrun.column_type("t", "a", "number"), "numeric(10,2)")
            self.assertEqual(pgrun.column_type("t", "b", "integer"), "BIGINT")
        finally:
            pgrun._ACTIVE.reset(tok)


if __name__ == "__main__":
    unittest.main()
