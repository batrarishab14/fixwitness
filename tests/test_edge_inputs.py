"""Behaviour changes that only show on particular input rows."""

import unittest

try:
    import duckdb  # noqa: F401
    import sqlglot  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

from fixwitness import sqlequiv


def verdict(old, new, schema, constraints=None):
    return sqlequiv.check_equivalence(old, new, schema, constraints=constraints)["verdict"]


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class TestEdgeInputs(unittest.TestCase):
    def test_two_like_patterns_in_one_value(self):
        old = ("select id, case when reason ilike '%damage%' then 'd' when reason ilike '%late%' then 'l' "
               "when reason ilike '%fraud%' then 'f' end as g from r")
        new = ("select id, case when reason ilike '%fraud%' then 'f' when reason ilike '%damage%' then 'd' "
               "when reason ilike '%late%' then 'l' end as g from r")
        self.assertEqual(verdict(old, new, {"r": {"id": "integer", "reason": "text"}}), "different")

    def test_delimiter_twice(self):
        old = "select nullif(split_part(email, '@', 2), '') as d from a"
        new = "select nullif(regexp_extract(email, '@(.*)$', 1), '') as d from a"
        self.assertEqual(verdict(old, new, {"a": {"email": "text"}}), "different")

    def test_round_swapped_for_cast_on_a_half(self):
        old = "select cast(round(case period when 'annual' then price / 12.0 end) as bigint) as m from p"
        new = "select cast(case period when 'annual' then price / 12.0 end as bigint) as m from p"
        self.assertEqual(verdict(old, new, {"p": {"period": "text", "price": "integer"}}), "different")

    def test_filter_moved_past_a_window_with_a_declared_key(self):
        schema = {"o": {"order_id": "integer", "customer_id": "integer", "status": "text"}}
        keys = {"o": {"unique": [["order_id"]], "not_null": ["order_id"], "primary_key": None}}
        old = ("select order_id, row_number() over (partition by customer_id order by order_id) as n from o "
               "where status <> 'cancelled'")
        new = ("select order_id, n from (select order_id, status, row_number() over (partition by customer_id "
               "order by order_id) as n from o) where status <> 'cancelled'")
        self.assertEqual(verdict(old, new, schema, keys), "different")

    def test_count_distinct_parent_with_declared_keys(self):
        schema = {"orders": {"order_id": "integer", "customer_id": "integer"},
                  "items": {"item_id": "integer", "order_id": "integer"}}
        keys = {"orders": {"unique": [["order_id"]], "not_null": ["order_id"], "primary_key": None},
                "items": {"unique": [["item_id"]], "not_null": ["item_id"], "primary_key": None}}
        old = ("select count(distinct o.customer_id) as buyers from items i join orders o on o.order_id = i.order_id")
        new = old.replace("count(distinct o.customer_id)", "count(o.customer_id)")
        self.assertEqual(verdict(old, new, schema, keys), "different")


if __name__ == "__main__":
    unittest.main()
