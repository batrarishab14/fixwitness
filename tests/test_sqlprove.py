"""Proof stage (sqlprove): sound rewrites are proved, near-misses are never proved. Plain unittest, skips without sqlglot/duckdb."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

try:
    import duckdb  # noqa: F401
    import sqlglot  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

if HAVE:
    from fixwitness import sqlequiv
    from fixwitness.sqlprove import prove

SCHEMA = {"t": {"a": "integer", "b": "integer", "s": "text"}, "u": {"a": "integer", "k": "integer"}}


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class ProvedTests(unittest.TestCase):
    def assertProved(self, old, new, rule=None, **kw):
        p = prove(old, new, kw.get("od"), kw.get("od"), kw.get("ordered", False))
        self.assertIsNotNone(p, f"expected a proof: {old!r} vs {new!r}")
        if rule:
            self.assertIn(rule, p["rules"])
        return p

    def assertNotProved(self, old, new, **kw):
        self.assertIsNone(prove(old, new, kw.get("od"), kw.get("nd", kw.get("od")), kw.get("ordered", False)),
                          f"wrongly proved: {old!r} vs {new!r}")

    def test_identical_after_parse(self):
        p = self.assertProved("select a from t where a > 1", "SELECT a -- c\nFROM t WHERE a > 1")
        self.assertEqual(p["stage"], "identical after parsing")

    def test_rules(self):
        self.assertProved("select s, sum(a) as r from t group by s", "select s, sum(a) as r from t group by 1", "group-order-ordinal")
        self.assertProved("select a from t where a > 1", "select a from t where 1 < a", "compare-flip")
        self.assertProved("select a from t where a = b", "select a from t where b = a")
        self.assertProved("select a from t where not (a = b)", "select a from t where a <> b", "not-eq")
        self.assertProved("select a from t where a between 1 and 5", "select a from t where a >= 1 and a <= 5", "between")
        self.assertProved("select a from t where a in (3, 1, 2)", "select a from t where a in (1, 2, 3)", "in-list-order")
        self.assertProved("select a from t where a > 1 and b < 2", "select a from t where b < 2 and a > 1", "and-or-order")
        self.assertProved("select a from t where a > 1 or b < 2", "select a from t where b < 2 or a > 1")
        self.assertProved("select count(*) as n from t", "select count(1) as n from t", "count-star")
        self.assertProved("select case when a > 1 then b else null end as x from t", "select case when a > 1 then b end as x from t", "case-else-null")
        self.assertProved("select a from t order by a", "select a from t", "drop-order-by")
        self.assertProved("select a from t where not (b is not null)", "select a from t where b is null", "double-not")
        self.assertProved("select a from t union select a from u", "select a from u union select a from t", "union-order")
        self.assertProved("select a from t union all select a from u", "select a from u union all select a from t")

    def test_near_misses_are_not_proved(self):
        self.assertNotProved("select a from t where a > 1", "select a from t where a >= 1")
        self.assertNotProved("select a from t where a between 1 and 5", "select a from t where a > 1 and a < 5")
        self.assertNotProved("select a from t where a > 1 and b < 2", "select a from t where a > 1 or b < 2")
        self.assertNotProved("select a from t where a in (1, 2)", "select a from t where a in (1, 3)")
        self.assertNotProved("select a, b from t group by 1, 2", "select a, b from t group by 2, 1 having a > 0")
        self.assertNotProved("select a from t where a > 1", "select a from t where 1 > a")
        self.assertNotProved("select a from t where not (a < b)", "select a from t where a < b")
        self.assertNotProved("select a from t order by a", "select a from t", ordered=True)
        self.assertNotProved("select a from t order by a limit 3", "select a from t limit 3")
        self.assertNotProved("select a - b from t", "select b - a from t")
        self.assertNotProved("select a from t where a > 1 and (b < 2 or s = 'x')", "select a from t where (a > 1 and b < 2) or s = 'x'")
        self.assertNotProved("select a from t where a > 1 or b < 2 and s = 'x'", "select a from t where (a > 1 or b < 2) and s = 'x'")

    def test_union_near_misses(self):
        self.assertNotProved("select a from t union select a from u", "select a from u union all select a from t")
        self.assertNotProved("select a from t except select a from u", "select a from u except select a from t")
        self.assertNotProved("select a as x from t union select a as y from u", "select a as y from u union select a as x from t")
        self.assertNotProved("select a from t union all select a from u union select a from t", "select a from t union select a from u union all select a from t")
        self.assertNotProved("select a from t union select a from u order by a limit 1", "select a from u union select a from t order by a limit 1")

    def test_null_semantics_m23_never_proved(self):
        self.assertNotProved("select a from t where a not in (select k from u)",
                             "select a from t where not exists (select 1 from u where u.k = t.a)")
        self.assertNotProved("select a from t where a not in (select k from u)",
                             "select a from t where a in (select k from u) is not true")

    def test_no_reorder_around_division_or_cast(self):
        self.assertNotProved("select a from t where b <> 0 and a / b > 1", "select a from t where a / b > 1 and b <> 0")
        self.assertNotProved("select a from t where b <> 0 and cast(s as integer) > 1", "select a from t where cast(s as integer) > 1 and b <> 0")

    def test_output_column_names_matter(self):
        self.assertNotProved("select count(*) from t", "select count(1) from t")
        self.assertNotProved("select a between 1 and 2 from t", "select a >= 1 and a <= 2 from t")
        self.assertNotProved("select a as x from t", "select a as y from t")

    def test_dialects_are_not_mixed(self):
        q = "select b from t order by a desc"
        self.assertIsNone(prove(q, q, "snowflake", "trino"))
        self.assertNotProved("select b from t order by a desc", "select b from t order by a desc nulls last", od="postgres", ordered=True)

    def test_unparseable_and_multi_statement(self):
        self.assertNotProved("select a from t", "select a from t where")
        self.assertNotProved("select a from t; select b from t", "select b from t; select a from t")


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class IntegrationTests(unittest.TestCase):
    def test_verdict_wording_and_replay(self):
        r = sqlequiv.check_equivalence("select a from t where a > 1 and b < 2", "select a from t where b < 2 and 1 < a", SCHEMA)
        self.assertEqual(r["verdict"], "equivalent")
        self.assertEqual(r["inputs_run"], 0)
        self.assertTrue(r["detail"].startswith("proved equivalent (stage: canonical form; rules used:"))
        self.assertIn("Proved, not sampled", sqlequiv.render(r))
        ok, _ = sqlequiv.replay_proof(r)
        self.assertTrue(ok)

    def test_unproved_pair_still_sampled(self):
        r = sqlequiv.check_equivalence("select a from t where a > 1", "select a from t where a >= 1", SCHEMA)
        self.assertEqual(r["verdict"], "different")
        r = sqlequiv.check_equivalence("select a from t where a not in (select k from u)",
                                       "select a from t where not exists (select 1 from u where u.k = t.a)", SCHEMA)
        self.assertEqual(r["verdict"], "different")  # M23: NULL in u.k

    def test_prove_off_samples(self):
        r = sqlequiv.check_equivalence("select a from t order by a", "select a from t", SCHEMA, prove=False)
        self.assertGreater(r["inputs_run"], 0)
        self.assertIn("no difference on", r["detail"])
        self.assertIn("not a formal proof", sqlequiv.render(r))

    def test_query_that_does_not_run_is_not_proved(self):
        r = sqlequiv.check_equivalence("select zz from t", "select zz from t", SCHEMA)
        self.assertNotEqual(r["verdict"], "equivalent")


if __name__ == "__main__":
    unittest.main()
