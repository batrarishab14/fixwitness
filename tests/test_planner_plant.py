# the implementation must make them pass without editing them.
"""Regression tests."""
import pytest
import csv
import io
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

PARENTS = {"parents": {"child_id": "text", "parent_resource_type": "text", "distance": "integer",
                       "parent_is_excluded": "integer", "child_is_excluded": "integer"}}
DJ_OLD = ("select child_id from parents where parent_is_excluded = 0 and child_is_excluded = 0 "
          "and parent_resource_type = 'model'")
DJ_NEW = DJ_OLD.replace("'model'", "'seed'")

REL = {"rel": {"parent_id": "text", "child_id": "text", "parent_resource_type": "text", "distance": "integer",
               "pe": "integer", "ce": "integer"}}
FAN = """with models_without_children as (
  select parent_id from rel
  where pe = 0 and ce = 0 and parent_resource_type = 'model'
  group by parent_id
  having max(distance) = {n}
)
select rel.parent_id, rel.child_id from rel
join models_without_children mwc on rel.child_id = mwc.parent_id
where rel.pe = 0 and rel.ce = 0 and rel.parent_resource_type = 'model'"""


def _rows(text):
    return list(csv.DictReader(io.StringIO(text)))


def _check(old, new, schema, **kw):
    return sqlequiv.check_equivalence(old, new, schema, prove=False, planner=True, **kw)


@unittest.skipUnless(sqlglot and duckdb, "requires sqlglot and duckdb")
class PlantEndToEndTest(unittest.TestCase):
    def test_a_direct_join_shape(self):
        rec = _check(DJ_OLD, DJ_NEW, PARENTS)
        self.assertEqual(rec["verdict"], "different", rec.get("detail"))
        rows = _rows(rec["counterexample"]["tables"]["parents"])
        self.assertTrue(any(r["parent_resource_type"] in ("model", "seed") and r["parent_is_excluded"] == "0"
                            and r["child_is_excluded"] == "0" for r in rows), rows)
        self.assertGreaterEqual(rec["planner"]["plant"]["inputs"], 1)

    def test_b_fanout_having_max(self):
        rec = _check(FAN.format(n=0), FAN.format(n=1), REL)
        self.assertEqual(rec["verdict"], "different", rec.get("detail"))

    def test_c_aggregate_group_at_threshold(self):
        rec = _check("select g from o group by g having sum(x) > 100", "select g from o group by g having sum(x) >= 100",
                     {"o": {"g": "integer", "x": "integer"}})
        self.assertEqual(rec["verdict"], "different", rec.get("detail"))
        rows = _rows(rec["counterexample"]["tables"]["o"])
        sums = {}
        for r in rows:
            if r["g"] != "" and r["x"] != "":
                sums[r["g"]] = sums.get(r["g"], 0) + int(r["x"])
        self.assertIn(100, sums.values())

    def test_flag_off_record_has_no_planner(self):
        rec = sqlequiv.check_equivalence(DJ_OLD, DJ_NEW, PARENTS, prove=False)
        self.assertNotIn("planner", rec)


@unittest.skipUnless(sqlglot, "requires sqlglot")
class PlantUnitTest(unittest.TestCase):
    def test_target_and_harvest(self):
        t = planner.Target("t", "a", 5, "bounds")
        self.assertIsNone(t.agg)
        hash(t)   # frozen
        targets = planner.targets_from_harvest(sqlequiv.harvest_bounds("select a from t where a > 5"),
                                               sqlequiv.harvest_agg_thresholds("select g from o group by g having sum(x) > 100"))
        self.assertTrue({4, 5, 6} <= {x.value for x in targets if x.agg is None})
        aggs = [x for x in targets if x.agg]
        self.assertTrue(any(x.agg["fn"] == "sum" and x.agg["threshold"] == 100 and x.column == "x" for x in aggs), aggs)

    def test_d_primary_key_legality(self):
        from fixwitness.constraints import breaks, parse_constraints
        ddl = "create table o (g integer primary key, x integer not null);"
        schema = sqlequiv.parse_schema(ddl, None)
        cons = parse_constraints(ddl, extended=True)
        specs = planner.specs_from(schema, cons)
        old, new = "select g, x from o where x > 10 and g > 0", "select g, x from o where x >= 10 and g > 0"
        targets = planner.targets_from_harvest(sqlequiv.harvest_bounds(old, new), None)
        base = planner.legal_base(specs, __import__("random").Random(1))
        out = planner.plant(schema, specs, dict(sqlequiv._POOLS), sqlequiv.join_key_classes(schema, old, new), old, new,
                            None, base, targets)
        self.assertTrue(out)
        for label, tables in out:
            self.assertEqual(breaks(tables, cons), [], label)

    def test_e_unparsable_and_contradiction(self):
        schema = {"t": {"a": "integer", "b": "integer"}}
        self.assertEqual(planner.plant(schema, None, dict(sqlequiv._POOLS), [], "select from where (((", "select 1",
                                       None, sqlequiv._typical(schema, __import__("random").Random(1)),
                                       [planner.Target("t", "a", 4, "bounds")]), [])
        report = {}
        planner.plant(schema, None, dict(sqlequiv._POOLS), [], "select a from t where b > 5 and b < 3",
                      "select a from t where b > 6 and b < 3", None, sqlequiv._typical(schema, __import__("random").Random(1)),
                      [planner.Target("t", "b", 4, "bounds")], report=report)
        self.assertIn(("t", "b", 4), [tuple(u[:3]) for u in report.get("unplanted", [])])

    def test_f_flag_off_inputs_unchanged(self):
        a = sqlequiv.generate_inputs(PARENTS, witness_sqls=(DJ_OLD, DJ_NEW))
        b = sqlequiv.generate_inputs(PARENTS, witness_sqls=(DJ_OLD, DJ_NEW), specs=None)
        self.assertEqual(json.dumps([[i.label, i.tables] for i in a], default=str),
                         json.dumps([[i.label, i.tables] for i in b], default=str))

    def test_g_skeleton_rows(self):
        base = sqlequiv._typical(PARENTS, __import__("random").Random(3))
        key = [[("parents", "child_id")]]   # child_id is the join key in the real model; this one-table excerpt has no join
        tables = planner.skeleton_rows(PARENTS, None, key, DJ_OLD, DJ_NEW, None, base, "parents", 3)
        rows = tables["parents"]
        self.assertEqual(len(rows), 3)
        self.assertEqual(len({r["child_id"] for r in rows}), 1)
        for r in rows:
            self.assertEqual((r["parent_is_excluded"], r["child_is_excluded"]), (0, 0))
        over = planner.skeleton_rows(PARENTS, None, key, DJ_OLD, DJ_NEW, None, base, "parents", 3,
                                     overrides={"distance": [7, 8, 9]})
        self.assertEqual([r["distance"] for r in over["parents"]], [7, 8, 9])
        for a, b in zip(rows, over["parents"]):
            self.assertEqual({k: v for k, v in a.items() if k != "distance"}, {k: v for k, v in b.items() if k != "distance"})


class PlantValueTypeTest(unittest.TestCase):
    """Regression tests."""

    def test_fits_kind(self):
        from fixwitness import planner
        self.assertFalse(planner._fits_kind("timestamp", 0))
        self.assertTrue(planner._fits_kind("timestamp", "2024-01-01 00:00:00"))
        self.assertFalse(planner._fits_kind("date", 1))
        self.assertTrue(planner._fits_kind("integer", 3))
        self.assertFalse(planner._fits_kind("integer", True))
        self.assertTrue(planner._fits_kind("number", 2.5))

    @pytest.mark.needs("duckdb", "sqlglot")
    def test_rank_filter_on_timestamp_order_is_not_an_error(self):
        from fixwitness import sqlequiv
        schema = {"s": {"id": "integer", "k": "integer", "started_at": "timestamp"}}
        old = ("select id, k from (select id, k, row_number() over (partition by k order by started_at desc, id desc) as rn "
               "from s) where rn = 1")
        new = "select id, k from s qualify row_number() over (partition by k order by started_at desc, id desc) = 1"
        r = sqlequiv.check_equivalence(old, new, schema, old_dialect="duckdb", new_dialect="duckdb", planner=True)
        self.assertEqual(r["verdict"], "equivalent", r.get("detail"))


if __name__ == "__main__":
    unittest.main()
