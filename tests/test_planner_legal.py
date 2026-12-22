"""Regression tests."""
import csv
import io
import json
import random
import unittest

from fixwitness import planner, sqlequiv
from fixwitness.constraints import breaks, intersect, merge, for_schema, parse_constraints, split_inputs

try:
    import sqlglot  # noqa: F401
except ImportError:
    sqlglot = None
try:
    import duckdb  # noqa: F401
except ImportError:
    duckdb = None

DDL = """create table parent (id bigint primary key, name text not null);
create table child (
  id int primary key,
  parent_id bigint not null references parent (id),
  qty int not null check (qty >= 1),
  score double check (score <= 100),
  code text unique,
  amount int
);
create table link (a int, b int, primary key (a, b), foreign key (a) references child (id));"""

EXPECTED = {
    "parent": {"not_null": ["name", "id"], "unique": [["id"]], "primary_key": ["id"], "int_bits": {"id": 64}},
    "child": {"not_null": ["parent_id", "qty", "id"], "unique": [["code"], ["id"]], "primary_key": ["id"],
              "foreign_keys": {"parent_id": ["parent", "id"]}, "min": {"qty": 1}, "max": {"score": 100},
              "int_bits": {"id": 32, "parent_id": 64, "qty": 32, "amount": 32}},
    "link": {"not_null": ["a", "b"], "unique": [["a", "b"]], "primary_key": ["a", "b"],
             "foreign_keys": {"a": ["child", "id"]}, "int_bits": {"a": 32, "b": 32}},
}

WIDE = """create table p (id bigint primary key, k1 int not null, k2 int not null, unique (k1, k2));
create table q (id int primary key, pid bigint not null references p (id), lo int check (lo > 5), hi smallint check (hi < 100),
                big bigint, note text);"""


def _fk_ok(tables, cons):
    for t, info in cons.items():
        for c, (pt, pc) in info.get("foreign_keys", {}).items():
            keys = {r[pc] for r in tables.get(pt, [])}
            if any(r.get(c) is not None and r[c] not in keys for r in tables.get(t, [])):
                return False
    return True


@unittest.skipUnless(sqlglot, "requires sqlglot")
class PlannerLegalTest(unittest.TestCase):
    def test_c_parse_extended_keys(self):
        self.assertEqual(parse_constraints(DDL, extended=True), EXPECTED)

    def test_c_flag_off_parse_unchanged(self):
        plain = parse_constraints(DDL)
        self.assertEqual(plain, parse_constraints(DDL, extended=False))
        for info in plain.values():
            self.assertEqual(set(info), {"not_null", "unique", "primary_key"})
        self.assertEqual(parse_constraints("create table t (a int, b text);"), {})

    def test_carry_through_merge_intersect_for_schema(self):
        c = parse_constraints(DDL, extended=True)
        self.assertEqual(merge(c, {})["child"]["min"], {"qty": 1})
        self.assertEqual(intersect(c, c)["child"]["foreign_keys"], {"parent_id": ["parent", "id"]})
        self.assertNotIn("min", intersect(c, parse_constraints(DDL)).get("child", {}))
        schema = {"CHILD": {"ID": "integer", "QTY": "integer"}}
        self.assertEqual(for_schema(c, schema)["CHILD"]["min"], {"QTY": 1})

    def test_a_legal_base_200_seeds(self):
        for ddl in (DDL, WIDE):
            cons = parse_constraints(ddl, extended=True)
            schema = sqlequiv.parse_schema(ddl, None)
            specs = planner.specs_from(schema, cons)
            for seed in range(200):
                rows = planner.legal_base(specs, random.Random(seed))
                self.assertEqual(breaks(rows, cons), [], (seed, rows))
                self.assertTrue(_fk_ok(rows, cons), (seed, rows))
                self.assertTrue(all(r["qty"] >= 1 for r in rows.get("child", [])))
                self.assertTrue(all(r["lo"] is None or r["lo"] >= 6 for r in rows.get("q", [])))
                self.assertTrue(all(r["hi"] is None or r["hi"] <= 99 for r in rows.get("q", [])))

    def test_b_clamp_pool_bits(self):
        pool = [None, 0, 1, -1, 2147483647, 2147483648, 9999999999]
        int32 = planner.ColumnSpec("a", "integer", int_bits=32)
        self.assertEqual(planner.clamp_pool(int32, pool), [None, 0, 1, -1, 2147483647])
        self.assertEqual(planner.clamp_pool(planner.ColumnSpec("a", "integer", nullable=False, int_bits=64), pool),
                         [0, 1, -1, 2147483647, 2147483648, 9999999999])
        self.assertEqual(planner.clamp_pool(planner.ColumnSpec("a", "integer", int_bits=16), pool), [None, 0, 1, -1])

    def test_unconstrained_schema_unchanged_with_specs(self):
        schema = {"a": {"k": "integer", "v": "text"}, "b": {"k": "integer", "d": "date"}}
        off = sqlequiv.generate_inputs(schema)
        on = sqlequiv.generate_inputs(schema, specs=planner.specs_from(schema, {}))
        self.assertEqual(json.dumps([[i.label, i.tables] for i in off], default=str),
                         json.dumps([[i.label, i.tables] for i in on], default=str))
        self.assertEqual(planner.legal_base(planner.specs_from(schema, {}), random.Random(7)),
                         sqlequiv._typical(schema, random.Random(7)))

    def test_e_flag_off_unchanged(self):
        schema = sqlequiv.parse_schema(DDL, None)
        a = sqlequiv.generate_inputs(schema)
        b = sqlequiv.generate_inputs(schema, specs=None)
        self.assertEqual(json.dumps([[i.label, i.tables] for i in a], default=str),
                         json.dumps([[i.label, i.tables] for i in b], default=str))

    def test_d_no_illegal_ordinary_inputs(self):
        # deliberate buckets (a NULL planted in a column, a duplicated row or key, an emptied parent table, the fixed
        # boundary values and the join-multiplicity shapes) may still break a rule: they are what the illegal track is for.
        # The ordinary rows (typical, one value per column from the column's own pool, random tables) must be legal.
        ddl = """create table c (id int primary key, region text not null);
        create table o (id int primary key, cid int not null references c (id), amt int not null check (amt >= 0));
        create table p (oid int not null references o (id), v double);"""
        cons = parse_constraints(ddl, extended=True)
        schema = sqlequiv.parse_schema(ddl, None)
        inputs = sqlequiv.generate_inputs(schema, specs=planner.specs_from(schema, cons))
        legal, illegal, _ = split_inputs(inputs, schema, cons, sqlequiv.Input)
        bad = [(i.label, why) for i, why in illegal
               if i.label.startswith(("typical rows", "random #")) or (" in one row" in i.label and "NULL" not in i.label
                                                                        and "(boundary)" not in i.label and ".id = " not in i.label
                                                                        and ".cid = " not in i.label and ".oid = " not in i.label)]
        self.assertEqual(bad, [])
        for i in legal:
            self.assertEqual(breaks(i.tables, cons), [], i.label)

    def test_g_int32_values(self):
        ddl = "create table t (a int not null, s smallint not null);"
        cons = parse_constraints(ddl, extended=True)
        schema = sqlequiv.parse_schema(ddl, None)
        inputs = sqlequiv.generate_inputs(schema, specs=planner.specs_from(schema, cons))
        legal, _, _ = split_inputs(inputs, schema, cons, sqlequiv.Input)
        vals = [r["a"] for i in legal for r in i.tables["t"]]
        svals = [r["s"] for i in legal for r in i.tables["t"]]
        self.assertTrue(vals and all(-2 ** 31 <= v <= 2147483647 for v in vals))
        self.assertTrue(svals and all(-2 ** 15 <= v < 2 ** 15 for v in svals))


def _rows(text):
    return list(csv.DictReader(io.StringIO(text)))


@unittest.skipUnless(sqlglot and duckdb, "requires sqlglot and duckdb")
class PlannerLegalEndToEndTest(unittest.TestCase):
    DDL = "create table t (id integer primary key, v integer not null);"

    def _check(self, old, new):
        cons = parse_constraints(self.DDL, extended=True)
        schema = sqlequiv.parse_schema(self.DDL, None)
        return sqlequiv.check_equivalence(old, new, schema, constraints=cons, planner=True, prove=False)

    def test_f_equivalent_on_integers(self):
        rec = self._check("select id, sum(v) as s from t where v > 0 group by id",
                          "select id, sum(v) as s from t where v >= 1 group by id")
        self.assertEqual(rec["verdict"], "equivalent", rec.get("detail"))
        self.assertNotIn("assumed_constraints", rec)
        self.assertNotIn("illegal_counterexample", rec)
        self.assertTrue(rec["planner"]["legal_base"])

    def test_f_different_with_legal_counterexample(self):
        rec = self._check("select id, sum(v) as s from t where v > 0 group by id",
                          "select id, sum(v) as s from t where v >= 0 group by id")
        self.assertEqual(rec["verdict"], "different", rec.get("detail"))
        rows = [{"id": int(r["id"]), "v": int(r["v"])} for r in _rows(rec["counterexample"]["tables"]["t"])]
        self.assertEqual(breaks({"t": rows}, parse_constraints(self.DDL, extended=True)), [])

    def test_flag_off_record_has_no_planner(self):
        schema = sqlequiv.parse_schema(self.DDL, None)
        rec = sqlequiv.check_equivalence("select v from t", "select v from t where v > 0", schema,
                                         constraints=parse_constraints(self.DDL), prove=False)
        self.assertNotIn("planner", rec)
        self.assertEqual(set(rec["constraints"]["t"]), {"not_null", "unique", "primary_key"})


if __name__ == "__main__":
    unittest.main()
