"""Regression tests."""
import unittest

try:
    import duckdb  # noqa: F401
    import sqlglot  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

if HAVE:
    from fixwitness import sqlequiv, witness

SCHEMA = {"rel": {"child_id": "integer", "parent": "text", "parent_type": "text", "child_type": "text", "distance": "integer",
                  "p_ex": "boolean", "c_ex": "boolean"}}

DIRECT = """
with d as (select * from rel where child_type = '{ct}' and distance = 1 and p_ex = cast(0 as boolean) and c_ex = cast(0 as boolean)),
j as (select child_id, case when sum(case when parent_type = 'model' then 1 else 0 end) > 0
                             and sum(case when parent_type = 'source' then 1 else 0 end) > 0 then 1 else 0 end as keep_row
      from d group by child_id)
select d.parent, d.parent_type from d inner join j on d.child_id = j.child_id where j.keep_row = 1
"""

FANOUT = """
with s as (select * from rel where distance = 1 and parent_type = 'source' and child_type = '{ct}'
           and p_ex = cast(0 as boolean) and c_ex = cast(0 as boolean))
select parent from s group by parent having count(*) > 1
"""

JOINS = """
with a as (select * from rel where c_ex = cast(0 as boolean) and child_type = '{ct}')
select child_id from a where distance = 1 group by child_id having count(distinct parent) >= 7
"""


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class WitnessRowTests(unittest.TestCase):
    def check(self, template, a, b):
        return sqlequiv.check_equivalence(template.format(ct=a), template.format(ct=b), SCHEMA, prove=False)["verdict"]

    def test_join_key_and_all_filters_together(self):
        self.assertEqual(self.check(DIRECT, "model", "seed"), "different")

    def test_group_count_threshold_with_filters(self):
        self.assertEqual(self.check(FANOUT, "model", "seed"), "different")

    def test_distinct_count_threshold_with_filters(self):
        self.assertEqual(self.check(JOINS, "model", "seed"), "different")

    def test_control_identical_queries_not_flagged(self):
        for t in (DIRECT, FANOUT, JOINS):
            self.assertEqual(self.check(t, "model", "model"), "equivalent")

    def test_control_equivalent_rewrite_not_flagged(self):
        old = FANOUT.format(ct="model")
        new = old.replace("count(*) > 1", "count(*) >= 2")
        self.assertEqual(sqlequiv.check_equivalence(old, new, SCHEMA, prove=False)["verdict"], "equivalent")

    def test_witness_inputs_are_deterministic_and_bounded(self):
        old, new = DIRECT.format(ct="model"), DIRECT.format(ct="seed")
        pools = dict(sqlequiv._POOLS)
        a = witness.witness_inputs(SCHEMA, pools, [], old, new)
        b = witness.witness_inputs(SCHEMA, pools, [], old, new)
        self.assertEqual(a, b)
        self.assertTrue(0 < len(a) <= witness.MAX_WITNESS)
        for _, tables in a:
            for rows in tables.values():
                self.assertLessEqual(len(rows), 13)


if __name__ == "__main__":
    unittest.main()
