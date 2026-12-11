"""Schema-qualified table names (a.orders, b.orders) do not collide."""
import unittest

from fixwitness import sqlequiv as s

try:
    import duckdb  # noqa: F401
    import sqlglot  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False


def check(old, new, schema, **kw):
    return s.check_equivalence(old, new, schema, prove=False, **kw)


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class QualifiedNameTests(unittest.TestCase):
    def test_same_table_in_two_schemas_stays_two_tables(self):
        sch = s.parse_schema("create table a.orders(id int, amt double); create table b.orders(id int, amt double, x int);")
        self.assertEqual(sorted(sch), ["a__orders", "b__orders"])
        self.assertEqual(sorted(sch["a__orders"]), ["amt", "id"])
        self.assertEqual(sorted(sch["b__orders"]), ["amt", "id", "x"])

    def test_unique_qualified_table_keeps_its_bare_name(self):
        self.assertEqual(list(s.parse_schema("create table analytics.orders(id int);")), ["orders"])

    def test_json_keys_are_sanitized(self):
        self.assertEqual(list(s.parse_schema('{"a.orders": {"id": "int"}}')), ["a__orders"])

    def test_queries_read_the_right_table(self):
        sch = s.parse_schema("create table a.orders(id int, amt double); create table b.orders(id int, amt double, x int);")
        same = check("select o.id from a.orders o join b.orders p on o.id = p.id",
                     "select o.id from a.orders o join b.orders p on p.id = o.id", sch)
        self.assertEqual(same["verdict"], "equivalent")
        diff = check("select o.id from a.orders o join b.orders p on o.id = p.id",
                     "select o.id from a.orders o join b.orders p on p.x = o.id", sch)
        self.assertEqual(diff["verdict"], "different")

    def test_qualified_reference_to_a_bare_schema_table(self):
        r = check("select id from db.sch.orders where amt > 0", "select id from sch.orders where 0 < amt",
                  s.parse_schema("create table orders(id int, amt double);"))
        self.assertEqual(r["verdict"], "equivalent")


if __name__ == "__main__":
    unittest.main()
