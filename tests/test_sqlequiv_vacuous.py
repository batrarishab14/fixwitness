"""A sampled agreement that never exercised the query is REVIEW, not equivalent; schema-qualified names do not collide."""
import unittest

from fixwitness import sqlequiv as s

OID = s.parse_schema("create table orders(id int, amt double);")
JOIN = s.parse_schema("create table o(id int, k int); create table c(id int, nm text);")


def check(old, new, schema, **kw):
    return s.check_equivalence(old, new, schema, prove=False, **kw)


class VacuousTests(unittest.TestCase):
    def test_zero_rows_on_every_input_is_review(self):
        r = check("select id from orders where id > 5 and id < 3", "select id from orders where id > 5 and id < 2", OID)
        self.assertEqual(r["verdict"], "review")
        self.assertIn("zero rows", r["detail"])

    def test_dead_left_join_column_is_review(self):
        r = check("select o.id, c.nm from o left join c on c.id = o.k + 1000000",
                  "select o.id, c.nm from o left join c on c.id = 1000000 + o.k", JOIN)
        self.assertEqual(r["verdict"], "review")
        self.assertIn("nm", r["detail"])

    def test_live_columns_stay_equivalent(self):
        r = check("select o.id, c.nm from o left join c on c.id = o.k", "select o.id, c.nm from o left join c on o.k = c.id", JOIN)
        self.assertEqual(r["verdict"], "equivalent")

    def test_null_literal_column_is_not_dead(self):
        r = check("select id, null as legacy from orders", "select id, null as legacy from orders where 1 = 1", OID)
        self.assertEqual(r["verdict"], "equivalent")

    def test_a_difference_is_still_different(self):
        r = check("select id from orders where amt > 0", "select id from orders where amt >= 0", OID)
        self.assertEqual(r["verdict"], "different")

    def test_review_replays(self):
        r = check("select id from orders where id > 5 and id < 3", "select id from orders where id > 5 and id < 2", OID)
        ok, msg = s.replay_proof(r)
        self.assertTrue(ok, msg)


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
        r = check("select id from db.sch.orders where amt > 0", "select id from sch.orders where 0 < amt", OID)
        self.assertEqual(r["verdict"], "equivalent")


if __name__ == "__main__":
    unittest.main()
