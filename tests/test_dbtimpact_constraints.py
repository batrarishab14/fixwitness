"""dbt-impact honours the declared constraints: --schema PRIMARY KEY/UNIQUE/NOT NULL and the project's own dbt tests."""
import unittest

try:
    import duckdb  # noqa: F401
    import sqlglot  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

from fixwitness import constraints as C
from fixwitness import dbtimpact

if HAVE:
    from tests.test_dbtimpact import EV, M, STG0, STG1, _manifest

SCHEMA_PK = "create table events (user_id integer primary key, amount double);"
SCHEMA_PLAIN = "create table events (user_id integer, amount double);"


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class DbtImpactConstraintTests(unittest.TestCase):
    def run_impact(self, schema):
        m0 = _manifest({"stg_events": M(STG0, ["events"])}, EV)
        m1 = _manifest({"stg_events": M(STG1, ["events"])}, EV)
        return dbtimpact.dbt_impact(m0, m1, schema_text=schema)

    def test_duplicate_key_only_difference_is_same_with_caveat_not_differs(self):
        res = self.run_impact(SCHEMA_PK)
        row = res["models"][0]
        self.assertEqual(row["status"], "SAME")
        self.assertTrue(row["illegal_counterexample"]["breaks"])
        self.assertEqual(row["assumed_constraints"], row["illegal_counterexample"]["breaks"])
        self.assertIn("CAVEAT", row["evidence"])

    def test_without_the_constraint_it_still_differs(self):
        self.assertEqual(self.run_impact(SCHEMA_PLAIN)["status"], "DIFFERS")
        self.assertEqual(self.run_impact(None)["status"], "DIFFERS")


class ContractConversionTests(unittest.TestCase):
    contracts = [
        {"table": "events", "columns": ["user_id"], "test": "not_null", "from": "a"},
        {"table": "events", "columns": ["user_id"], "test": "unique", "from": "b"},
        {"table": "events", "columns": ["a", "b"], "test": "unique_combination_of_columns", "from": "c"},
        {"table": "events", "columns": ["status"], "test": "accepted_values", "values": ["x"], "from": "d"},
    ]

    def test_from_contracts(self):
        c = C.from_contracts(self.contracts)["events"]
        self.assertEqual(c["not_null"], ["user_id"])
        self.assertEqual(c["unique"], [["user_id"], ["a", "b"]])   # accepted_values is not a constraint here

    def test_intersect_keeps_only_what_both_sides_declare(self):
        old = C.from_contracts(self.contracts)
        new = C.from_contracts(self.contracts[:2])
        got = C.intersect(old, new)["events"]
        self.assertEqual((got["not_null"], got["unique"]), (["user_id"], [["user_id"]]))
        self.assertEqual(C.intersect(old, {}), {})

    def test_merge_and_for_schema_case_insensitive(self):
        merged = C.merge({"Events": {"not_null": ["User_Id"], "unique": [], "primary_key": None}}, C.from_contracts(self.contracts))
        self.assertEqual(set(merged), {"Events"})
        out = C.for_schema(merged, {"Events": {"user_id": "integer", "a": "text", "b": "text"}})
        self.assertEqual(out["Events"]["not_null"], ["user_id"])
        self.assertIn(["a", "b"], out["Events"]["unique"])


if __name__ == "__main__":
    unittest.main()


JOIN0 = ('select p.pod_id, p.cpu from "main"."raw_pods" p')
JOIN1 = ('select p.pod_id, p.cpu, o.tier from "main"."raw_pods" p left join "main"."raw_pools" o on p.pool_id = o.pool_id')
JOIN_MART = 'select pool_id, sum(cpu) as c from "main"."int_use" group by pool_id'


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class UndeclaredKeyTests(unittest.TestCase):
    """P-C02: a LEFT JOIN that adds an unused column fans out only when the right table repeats its join key. Without a
    declared key that is UNVERIFIED (UNDECLARED_KEY), not DIFFERS; a declared key makes it SAME; a change that
    does not need the duplicates still DIFFERS."""
    SRC = {"raw_pods": {}, "raw_pools": {}}

    def run_impact(self, schema, new_sql=JOIN1):
        m0 = _manifest({"int_use": M(JOIN0.replace("p.cpu", "p.cpu, p.pool_id"), ["raw_pods"]),
                        "mart": M(JOIN_MART, ["int_use"])}, self.SRC)
        m1 = _manifest({"int_use": M(new_sql.replace("p.cpu", "p.cpu, p.pool_id", 1), ["raw_pods", "raw_pools"]),
                        "mart": M(JOIN_MART, ["int_use"])}, self.SRC)
        return dbtimpact.dbt_impact(m0, m1, schema_text=schema)

    def row(self, res, name):
        return next(r for r in res["models"] if r["model"] == name)

    def test_no_declared_key_is_unverified_not_differs(self):
        mart = self.row(self.run_impact(None), "mart")
        self.assertEqual(mart["status"], "UNVERIFIED")
        self.assertEqual(mart["reason_code"], "UNDECLARED_KEY")
        self.assertIn("raw_pools.pool_id", mart["reason"])

    def test_declared_key_makes_it_same(self):
        schema = ("create table raw_pods (pod_id integer, cpu integer, pool_id integer);"
                  "create table raw_pools (pool_id integer primary key, tier text);")
        self.assertEqual(self.row(self.run_impact(schema), "mart")["status"], "SAME")

    def test_a_difference_that_does_not_need_duplicates_still_differs(self):
        res = self.run_impact(None, JOIN1.replace("o.tier", "o.tier, 1 as extra").replace(
            "left join", "inner join"))
        self.assertEqual(self.row(res, "mart")["status"], "DIFFERS")
