"""SQL written for SQLite, checked on DuckDB (`--dialect sqlite`): every translation is measured against a real SQLite,
and every refusal names a construct where the two engines differ. Also: the integer-division gate no longer stops a
division that is a real division on every engine, and a large declared schema is scoped to what the queries use."""
import pytest

pytest.importorskip("sqlglot")

import sqlite3
import sqlglot
import unittest

try:
    import duckdb  # noqa: F401
    import sqlglot  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

from fixwitness.standalone import verify_sql

SCHEMA = """
CREATE TABLE products (id INTEGER PRIMARY KEY, name TEXT NOT NULL, price REAL NOT NULL, qty INTEGER NOT NULL, kind TEXT);
CREATE TABLE sales (id INTEGER PRIMARY KEY, product_id INTEGER NOT NULL, units INTEGER NOT NULL, total INTEGER NOT NULL);
"""


def v(old, new, dialect="sqlite", schema=SCHEMA, **kw):
    return verify_sql(old, new, schema, dialect, max_cases=40, **kw)


def sqlite_rows(sql, rows):
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA)
    con.executemany("INSERT INTO sales VALUES (?,?,?,?)", rows)
    return sorted(con.execute(sql).fetchall(), key=repr)


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class IntegerDivision(unittest.TestCase):
    ROWS = [(1, 1, 7, 2), (2, 1, 9, 4), (3, 2, 5, 9)]

    def test_old_and_new_differ_only_under_sqlite_rules(self):
        old = "SELECT id, total / units AS r FROM sales"
        new = "SELECT id, total * 1.0 / units AS r FROM sales"
        # in SQLite the integer division truncates: 2 / 7 = 0, but 2 * 1.0 / 7 = 0.2857...
        self.assertNotEqual(sqlite_rows(old, self.ROWS), sqlite_rows(new, self.ROWS))
        r = v(old, new)
        self.assertEqual(r["status"], "FAIL_DIVERGENCE", r.get("detail"))   # plain DuckDB `/` would call these equal

    def test_same_integer_division_passes(self):
        r = v("SELECT id, total / units AS r FROM sales", "SELECT s.id, s.total / s.units AS r FROM sales s")
        self.assertEqual(r["status"], "PASS", r.get("detail"))

    def test_integer_division_explicit_floor_is_not_the_same(self):
        # CAST(... AS REAL) / ... is a real division; SQLite truncates the original, so the edit changes results
        r = v("SELECT id, total / units AS r FROM sales", "SELECT id, CAST(total AS REAL) / units AS r FROM sales")
        self.assertEqual(r["status"], "FAIL_DIVERGENCE", r.get("detail"))

    def test_unknown_operand_types_stay_no_verdict(self):
        r = v("SELECT id, (total + 0) / (SELECT MAX(units) FROM sales) AS r FROM sales",
              "SELECT id, (0 + total) / (SELECT MAX(units) FROM sales) AS r FROM sales")
        self.assertEqual(r["status"], "UNSURE")
        self.assertIn("integer division", r["detail"])

    def test_division_by_zero_is_null_like_sqlite(self):
        # SQLite: 5 / 0.0 is NULL. DuckDB gives inf, so an edit adding NULLIF(.., 0) must read as unchanged.
        r = v("SELECT id, price / qty AS r FROM products", "SELECT id, price / NULLIF(qty, 0) AS r FROM products")
        self.assertEqual(r["status"], "PASS", r.get("detail"))

    def test_float_operand_division_needs_no_dialect(self):
        # `100.0 * a / b` is a real division on every engine: the gate no longer stops it (no --dialect)
        r = verify_sql("SELECT id, ROUND(100.0 * units / total) AS p FROM sales",
                       "SELECT id, ROUND(100.0 * units / total, 0) AS p FROM sales", SCHEMA, None, max_cases=30)
        self.assertNotIn("integer division", r.get("detail", ""))

    def test_integer_division_without_dialect_is_still_no_verdict(self):
        r = verify_sql("SELECT id, total / units AS r FROM sales", "SELECT id, total / units AS q FROM sales",
                       SCHEMA, None, max_cases=30)
        self.assertEqual(r["status"], "UNSURE")
        self.assertIn("integer division", r["detail"])


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class SqliteOnly(unittest.TestCase):
    def test_iif_is_case(self):
        r = v("SELECT id, CASE WHEN units > 5 THEN 1 ELSE 0 END AS big FROM sales",
              "SELECT id, iif(units > 5, 1, 0) AS big FROM sales")
        self.assertEqual(r["status"], "PASS", r.get("detail"))
        r = v("SELECT id, CASE WHEN units > 5 THEN 1 ELSE 0 END AS big FROM sales",
              "SELECT id, iif(units >= 5, 1, 0) AS big FROM sales")
        self.assertEqual(r["status"], "FAIL_DIVERGENCE", r.get("detail"))

    def test_bare_column_with_primary_key_in_group_by(self):
        old = "SELECT p.id, p.name, p.price, SUM(s.units) AS u FROM products p JOIN sales s ON s.product_id = p.id " \
              "GROUP BY p.id, p.name, p.price"
        new = "SELECT p.id, p.name, p.price, SUM(s.units) AS u FROM products p JOIN sales s ON s.product_id = p.id " \
              "GROUP BY p.id"
        r = v(old, new)   # SQLite accepts `new` and p.name is the same on every row of a p.id group
        self.assertEqual(r["status"], "PASS", r.get("detail"))

    def test_bare_column_with_primary_key_still_catches_a_change(self):
        old = "SELECT p.id, p.name, SUM(s.units) AS u FROM products p JOIN sales s ON s.product_id = p.id GROUP BY p.id, p.name"
        new = "SELECT p.id, p.kind, SUM(s.units) AS u FROM products p JOIN sales s ON s.product_id = p.id GROUP BY p.id"
        r = v(old, new)
        self.assertEqual(r["status"], "FAIL_DIVERGENCE", r.get("detail"))

    def test_bare_column_not_determined_is_no_verdict(self):
        # SQLite takes `kind` from an arbitrary row of the group: not reproducible
        r = v("SELECT kind, name, COUNT(*) AS n FROM products GROUP BY kind, name",
              "SELECT kind, name, COUNT(*) AS n FROM products GROUP BY kind")
        self.assertEqual(r["status"], "UNSURE")
        self.assertIn("neither grouped nor aggregated", r["detail"])

    def test_round_with_digits_is_no_verdict(self):
        r = v("SELECT id, ROUND(price, 2) AS p FROM products", "SELECT id, ROUND(price, 2) AS q FROM products")
        self.assertEqual(r["status"], "UNSURE")
        self.assertIn("ROUND", r["detail"])

    def test_like_is_no_verdict(self):
        r = v("SELECT id FROM products WHERE name LIKE 'a%'", "SELECT id FROM products WHERE name LIKE 'a%' ")
        self.assertEqual(r["status"], "UNSURE")
        self.assertIn("LIKE", r["detail"])

    def test_cast_to_integer_is_no_verdict(self):
        r = v("SELECT id, CAST(price AS INTEGER) AS p FROM products", "SELECT id, CAST(price AS INTEGER) AS q FROM products")
        self.assertEqual(r["status"], "UNSURE")

    def test_date_function_is_no_verdict(self):
        r = v("SELECT id, strftime('%Y', name) AS y FROM products", "SELECT id, strftime('%Y', name) AS z FROM products")
        self.assertEqual(r["status"], "UNSURE")

    def test_unknown_function_is_no_verdict(self):
        r = v("SELECT id, total_changes() AS t FROM products", "SELECT id, total_changes() AS u FROM products")
        self.assertEqual(r["status"], "UNSURE")

    def test_null_order_matches_sqlite(self):
        # SQLite sorts NULL first when ascending: an ascending LIMIT keeps the NULL row, not the smallest price
        r = v("SELECT id FROM products ORDER BY kind LIMIT 2", "SELECT id FROM products ORDER BY kind NULLS LAST LIMIT 2")
        self.assertEqual(r["status"], "FAIL_DIVERGENCE", r.get("detail"))


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class Scoping(unittest.TestCase):
    def test_unused_tables_and_columns_are_left_out(self):
        extra = "".join(f"CREATE TABLE t{i} (id INTEGER PRIMARY KEY, a INTEGER, b TEXT);\n" for i in range(25))
        r = v("SELECT id, units FROM sales", "SELECT id, units FROM sales WHERE units IS NOT NULL OR units IS NULL",
              schema=SCHEMA + extra)
        self.assertIn(r["status"], ("PASS", "NEEDS_REVIEW"), r.get("detail"))
        self.assertEqual(sorted(r["schema"]), ["sales"])
        self.assertTrue(any("schema scoped" in n for n in r["notes"]), r["notes"])

    def test_star_keeps_every_column(self):
        r = v("SELECT * FROM sales", "SELECT * FROM sales", dialect=None)
        self.assertEqual(sorted(r["schema"]["sales"]), ["id", "product_id", "total", "units"])

    def test_scoping_still_finds_a_difference_in_a_kept_column(self):
        extra = "".join(f"CREATE TABLE t{i} (id INTEGER PRIMARY KEY, a INTEGER);\n" for i in range(10))
        r = v("SELECT id FROM sales WHERE units > 3", "SELECT id FROM sales WHERE units >= 3", dialect=None,
              schema=SCHEMA + extra)
        self.assertEqual(r["status"], "FAIL_DIVERGENCE", r.get("detail"))


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class TranslationMatchesSqlite(unittest.TestCase):
    """The translated SQL, run on DuckDB, gives SQLite's rows (the evidence behind the allowed constructs)."""

    def run_both(self, sql, rows):
        import duckdb
        from fixwitness.semantics import adjust
        from fixwitness.sqlequiv import parse_schema
        schema = parse_schema(SCHEMA)
        tree = sqlglot.parse_one(sql, read="sqlite")
        tree, _ = adjust(tree, "sqlite", schema)
        con = duckdb.connect()
        con.execute(SCHEMA.replace("REAL", "DOUBLE"))
        con.executemany("INSERT INTO sales VALUES (?,?,?,?)", rows)
        got = sorted(con.execute(tree.sql(dialect="duckdb")).fetchall(), key=repr)
        return sqlite_rows(sql, rows), got

    ROWS = [(1, 1, 7, 2), (2, 1, 9, -4), (3, 2, 5, 0), (4, 2, 0, 3), (5, 3, -2, 7)]

    def test_integer_division_truncates_toward_zero_and_zero_is_null(self):
        a, b = self.run_both("SELECT id, total / units, units / total, total % units FROM sales", self.ROWS)
        self.assertEqual(a, b)

    def test_float_division(self):
        a, b = self.run_both("SELECT id, 100.0 * total / units, total / (units + 0.0) FROM sales", self.ROWS)
        self.assertEqual(a, b)

    def test_order_by_with_nulls(self):
        import duckdb
        from fixwitness.semantics import adjust
        sql = "SELECT id FROM products ORDER BY kind, id LIMIT 3"
        s = sqlite3.connect(":memory:")
        s.executescript(SCHEMA)
        d = duckdb.connect()
        d.execute(SCHEMA.replace("REAL", "DOUBLE"))
        for row in [(1, "a", 1.0, 1, "x"), (2, "b", 1.0, 1, None), (3, "c", 1.0, 1, "a"), (4, "d", 1.0, 1, None)]:
            s.execute("INSERT INTO products VALUES (?,?,?,?,?)", row)
            d.execute("INSERT INTO products VALUES (?,?,?,?,?)", row)
        out = sqlglot.parse_one(sql, read="sqlite").sql(dialect="duckdb")
        self.assertEqual(s.execute(sql).fetchall(), d.execute(out).fetchall())


if __name__ == "__main__":
    unittest.main()
