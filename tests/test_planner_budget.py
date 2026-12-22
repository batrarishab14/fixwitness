# the implementation must make them pass without editing them.
"""Regression tests."""
import json
import unittest

from fixwitness import planner, sqlequiv

try:
    import sqlglot  # noqa: F401
except ImportError:
    sqlglot = None
try:
    import duckdb  # noqa: F401
except ImportError:
    duckdb = None


def _mk(mech, n, start=0):
    return [sqlequiv.Input(f"{mech} {start + i}", {"t": [{"v": start + i}]}, mechanism=mech) for i in range(n)]


class BudgetSelectTest(unittest.TestCase):
    def test_input_mechanism_default(self):
        self.assertEqual(sqlequiv.Input("x", {}).mechanism, "legacy")

    def test_quotas_sum(self):
        self.assertLessEqual(sum(planner.QUOTAS.values()), 0.9 + 1e-9)
        for m in ("base", "null_dup", "multiplicity", "random", "boundary", "gap", "fanout", "agg_threshold", "witness"):
            self.assertIn(m, planner.QUOTAS)

    def test_a_300_offered_max_200(self):
        offered = (_mk("base", 20) + _mk("null_dup", 60) + _mk("random", 120) + _mk("gap", 30, 1000) + _mk("fanout", 40, 2000)
                   + _mk("witness", 10, 3000) + _mk("boundary", 20, 4000))
        self.assertEqual(len(offered), 300)
        sel, rep = planner.budget_select(offered, 200)
        self.assertEqual(len(sel), 200)
        idx = {id(i): n for n, i in enumerate(offered)}
        self.assertEqual([idx[id(i)] for i in sel], sorted(idx[id(i)] for i in sel))   # original order kept
        for m, q in rep["quotas"].items():
            self.assertGreaterEqual(rep["kept"].get(m, 0), min(q, rep["offered"].get(m, 0)), m)
        self.assertEqual(sum(rep["kept"].values()) + sum(rep["dropped"].values()), 300)
        sel2, rep2 = planner.budget_select(offered, 200)
        self.assertEqual([i.label for i in sel], [i.label for i in sel2])
        self.assertEqual(rep, rep2)

    def test_a_nothing_dropped_when_it_fits(self):
        offered = _mk("random", 50) + _mk("gap", 10, 100)
        sel, rep = planner.budget_select(offered, 60)
        self.assertEqual([i.label for i in sel], [i.label for i in offered])
        self.assertEqual(sum(rep["dropped"].values()), 0)

    def test_b_starvation(self):
        offered = _mk("fanout", 40) + _mk("gap", 5, 100) + _mk("random", 100, 200) + _mk("base", 20, 400)
        sel, rep = planner.budget_select(offered, 100)
        self.assertEqual(rep["kept"]["gap"], 5)
        self.assertEqual(sum(1 for i in sel if i.mechanism == "gap"), 5)


@unittest.skipUnless(sqlglot, "requires sqlglot")
class TaggingTest(unittest.TestCase):
    SCHEMA = {"a": {"k": "integer", "v": "text"}, "b": {"k": "integer", "w": "date"}}
    OLD = "select a.k, b.w from a join b on a.k = b.k where a.v = 'x' and b.w > date '2024-03-01'"
    NEW = "select a.k, b.w from a left join b on a.k = b.k where a.v = 'x' and b.w > date '2024-03-01'"

    def _gen(self, **kw):
        return sqlequiv.generate_inputs(self.SCHEMA, 1337, 200, sqlequiv.harvest_dates(self.OLD, self.NEW),
                                        sqlequiv.harvest_strings(self.OLD, self.NEW), None, None,
                                        sqlequiv.harvest_bounds(self.OLD, self.NEW), sqlequiv.harvest_agg_thresholds(self.OLD, self.NEW),
                                        witness_sqls=(self.OLD, self.NEW), **kw)

    def test_c_flag_off_all_legacy(self):
        self.assertTrue(all(i.mechanism == "legacy" for i in self._gen()))

    def test_c_tags_do_not_change_order_or_digest(self):
        off = self._gen()
        on = self._gen(planner=True)
        # every legacy input is still there, in the same order (the planner may only add inputs, e.g. past the 40 cap)
        key = lambda i: json.dumps([i.label, i.tables], sort_keys=True, default=str)  # noqa: E731
        it = iter(key(i) for i in on)
        self.assertTrue(all(any(k == x for x in it) for k in (key(i) for i in off)))
        self.assertTrue(all(i.mechanism != "legacy" for i in on))
        self.assertIn("random", {i.mechanism for i in on})


@unittest.skipUnless(sqlglot and duckdb, "requires sqlglot and duckdb")
class PlannerRecordTest(unittest.TestCase):
    def test_d_n2_m18_shape(self):
        rec = sqlequiv.check_equivalence("select v from t where ts > timestamp '2024-03-31 12:00:00'",
                                         "select v from t where cast(ts as date) > date '2024-03-31'",
                                         {"t": {"ts": "timestamp", "v": "integer"}}, prove=False, planner=True)
        self.assertEqual(rec["verdict"], "different", rec.get("detail"))
        self.assertGreaterEqual(rec["planner"]["budget"]["kept"].get("gap", 0), 1)

    def test_e_unresolved_reported(self):
        # a changed condition no generated input makes true (coverage looks at each condition on its own, so a
        # contradiction such as `a > 5 and a < 3` does not count: each half is true on some input). The two queries do
        # differ on a 41-character string, which is exactly what the unresolved line warns about.
        rec = sqlequiv.check_equivalence("select a from t where length(s) > 40", "select a from t where length(s) > 41",
                                         {"t": {"a": "integer", "s": "text"}}, prove=False, planner=True)
        self.assertEqual(rec["verdict"], "equivalent", rec.get("detail"))
        self.assertTrue(rec["planner"]["unresolved"])
        self.assertIn("unresolved: ", sqlequiv.render(rec))
        ok = sqlequiv.check_equivalence("select v from t where v > 1", "select v from t where v >= 2",
                                        {"t": {"v": "integer"}}, prove=False, planner=True)
        self.assertNotIn("unresolved: ", sqlequiv.render(ok))

    def test_e_no_line_on_fail(self):
        rec = sqlequiv.check_equivalence("select v from t where v > 1 and v < 0", "select v from t where v > 2",
                                         {"t": {"v": "integer"}}, prove=False, planner=True)
        self.assertEqual(rec["verdict"], "different")
        self.assertNotIn("unresolved: ", sqlequiv.render(rec))

    def test_illegal_catches_counted(self):
        from fixwitness.constraints import parse_constraints
        ddl = "create table t (id integer primary key, v integer not null);"
        rec = sqlequiv.check_equivalence("select coalesce(v, 0) as v from t", "select v from t",
                                         sqlequiv.parse_schema(ddl, None), prove=False, planner=True,
                                         constraints=parse_constraints(ddl, extended=True))
        self.assertEqual(rec["verdict"], "equivalent", rec.get("detail"))
        self.assertGreaterEqual(rec["planner"]["illegal_catches"], 1)

    def test_f_flag_off_unchanged(self):
        schema = {"t": {"v": "integer"}}
        rec = sqlequiv.check_equivalence("select v from t where v > 1", "select v from t where v > 2", schema, prove=False)
        self.assertNotIn("planner", rec)
        self.assertEqual(sqlequiv.render(rec), "fixwitness sql-equiv: DIFFERENT - 1 rows vs 0 rows\nsmallest input found (typical rows):\n"
                         "  table t:\n    v\n    2\n  old result:\n    v\n    2\n  new result:\n    v")
        rec = sqlequiv.check_equivalence("select v from t where v > 1", "select v from t where v >= 2", schema, prove=False)
        self.assertEqual(sqlequiv.render(rec), "fixwitness sql-equiv: EQUIVALENT - no difference on 207 generated inputs\n"
                         "coverage: all 2 changed condition(s) were true and false on some generated input.\n"
                         "This is evidence on generated inputs, not a formal proof; replay it with `fixwitness sql-equiv --replay`.")
        self.assertTrue(all(i.mechanism == "legacy" for i in sqlequiv.generate_inputs(schema)))


if __name__ == "__main__":
    unittest.main()
