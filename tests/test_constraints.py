"""Declared constraints (PRIMARY KEY / UNIQUE / NOT NULL): legality check, repair, and the ILLEGAL_INPUT verdict."""
import unittest

from fixwitness import sqlequiv
from fixwitness.constraints import breaks, parse_constraints, repair, split_inputs

try:
    import sqlglot  # noqa: F401
except ImportError:
    sqlglot = None
try:
    import duckdb  # noqa: F401
except ImportError:
    duckdb = None
needs_sqlglot = unittest.skipIf(sqlglot is None, "needs sqlglot (the main test job does not install it)")

DDL = "create table t (id integer primary key, v integer not null, w integer, u text unique);"


@needs_sqlglot
class ParseTests(unittest.TestCase):
    def test_column_and_table_level(self):
        c = parse_constraints("create table t (a int primary key, b text not null, c int unique, d int, "
                              "e int not null, primary key (d, e), unique (b, c));")["t"]
        self.assertEqual(c["primary_key"], ["d", "e"])
        self.assertEqual(set(c["not_null"]), {"b", "e", "d"})
        self.assertIn(["b", "c"], c["unique"])
        self.assertIn(["c"], c["unique"])

    def test_no_constraints_and_json(self):
        self.assertEqual(parse_constraints("create table t (a int, b text);"), {})
        self.assertEqual(parse_constraints('{"t": {"a": "int"}}'), {})

    def test_explicit_null_is_nullable(self):
        self.assertEqual(parse_constraints("create table t (a int null, b int);"), {})


@needs_sqlglot
class BreaksTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cons = parse_constraints(DDL)

    def test_not_null_and_pk_null(self):
        self.assertTrue(breaks({"t": [{"id": 1, "v": None, "w": None, "u": None}]}, self.cons))
        self.assertTrue(breaks({"t": [{"id": None, "v": 1, "w": None, "u": None}]}, self.cons))

    def test_nullable_stays_legal_and_nulls_in_unique_do_not_collide(self):
        rows = [{"id": 1, "v": 1, "w": None, "u": None}, {"id": 2, "v": 1, "w": None, "u": None}]
        self.assertEqual(breaks({"t": rows}, self.cons), [])

    def test_duplicate_pk_and_unique(self):
        self.assertTrue(breaks({"t": [{"id": 1, "v": 1, "w": 1, "u": "a"}, {"id": 1, "v": 2, "w": 1, "u": "b"}]}, self.cons))
        self.assertTrue(breaks({"t": [{"id": 1, "v": 1, "w": 1, "u": "a"}, {"id": 2, "v": 2, "w": 1, "u": "a"}]}, self.cons))

    def test_composite_key_is_the_pair(self):
        c = parse_constraints("create table t (a int, b int, primary key (a, b));")
        self.assertEqual(breaks({"t": [{"a": 1, "b": 1}, {"a": 1, "b": 2}, {"a": 2, "b": 1}]}, c), [])
        self.assertTrue(breaks({"t": [{"a": 1, "b": 1}, {"a": 1, "b": 1}]}, c))

    def test_nan_in_not_null_double_is_legal(self):
        c = parse_constraints("create table t (x double not null);")
        self.assertEqual(breaks({"t": [{"x": float("nan")}]}, c), [])


@needs_sqlglot
class RepairTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cons = parse_constraints(DDL)

    schema = {"t": {"id": "integer", "v": "integer", "w": "integer", "u": "text"}}

    def test_repair_fixes_nulls_and_duplicates_and_leaves_nullable(self):
        rows = [{"id": 1, "v": None, "w": None, "u": "a"}, {"id": 1, "v": 3, "w": None, "u": "a"}]
        fixed = repair({"t": rows}, self.schema, self.cons)
        self.assertIsNotNone(fixed)
        self.assertEqual(breaks(fixed, self.cons), [])
        self.assertTrue(all(r["w"] is None for r in fixed["t"]))   # nullable column keeps its NULLs

    def test_split_keeps_legal_budget(self):
        mk = sqlequiv.Input
        ins = [mk("ok", {"t": [{"id": 1, "v": 1, "w": None, "u": None}]}),
               mk("null v", {"t": [{"id": 1, "v": None, "w": None, "u": None}]})]
        legal, illegal, repaired = split_inputs(ins, self.schema, self.cons, mk)
        self.assertEqual(len(illegal), 1)
        self.assertEqual(repaired, 0)   # the repaired copy equals the legal input already there: not added twice
        self.assertEqual(len(legal), 1)


@unittest.skipIf(duckdb is None or sqlglot is None, "needs duckdb and sqlglot")
class VerdictTests(unittest.TestCase):
    def run_check(self, old, new, ddl, constrained=True):
        schema = sqlequiv.parse_schema(ddl)
        cons = parse_constraints(ddl) if constrained else None
        return sqlequiv.check_equivalence(old, new, schema, None, None, 200, 1337, False, None, False, cons)

    def test_null_in_not_null_is_illegal_input_not_fail(self):
        ddl = "create table t (id integer primary key, v integer not null);"
        old, new = "select id, v from t where v is not null", "select id, v from t"
        self.assertEqual(self.run_check(old, new, ddl, constrained=False)["verdict"], "different")
        rec = self.run_check(old, new, ddl)
        self.assertEqual(rec["verdict"], "illegal_input")
        self.assertTrue(rec["illegal_counterexample"]["breaks"])
        self.assertIn("NOT a pass", sqlequiv.render(rec))

    def test_duplicate_pk_is_illegal_input(self):
        ddl = "create table t (id integer primary key, v integer);"
        rec = self.run_check("select distinct id from t", "select id from t", ddl)
        self.assertEqual(rec["verdict"], "illegal_input")

    def test_real_bug_on_legal_input_still_fails(self):
        ddl = "create table t (id integer primary key, v integer not null);"
        rec = self.run_check("select id from t where v > 5", "select id from t where v >= 5", ddl)
        self.assertEqual(rec["verdict"], "different")

    def test_nullable_column_still_gets_nulls(self):
        ddl = "create table t (id integer primary key, v integer);"
        rec = self.run_check("select id, v from t where v is not null", "select id, v from t", ddl)
        self.assertEqual(rec["verdict"], "different")

    def test_equal_queries_still_equivalent_and_replay(self):
        ddl = "create table t (id integer primary key, v integer not null);"
        rec = self.run_check("select id, v + 1 as x from t", "select id, 1 + v as x from t", ddl)
        self.assertEqual(rec["verdict"], "equivalent")
        ok, _ = sqlequiv.replay_proof(rec)
        self.assertTrue(ok)

    def test_illegal_input_replays(self):
        ddl = "create table t (id integer primary key, v integer not null);"
        rec = self.run_check("select id, v from t where v is not null", "select id, v from t", ddl)
        ok, msg = sqlequiv.replay_proof(rec)
        self.assertTrue(ok, msg)

    def test_no_constraints_declared_is_unchanged(self):
        ddl = "create table t (id integer, v integer);"
        a = self.run_check("select id from t where v > 5", "select id from t where v >= 5", ddl)
        b = sqlequiv.check_equivalence("select id from t where v > 5", "select id from t where v >= 5",
                                       sqlequiv.parse_schema(ddl), None, None, 200, 1337, False, None, False)
        self.assertEqual(a["inputs_digest"], b["inputs_digest"])
        self.assertNotIn("constraints", a)


if __name__ == "__main__":
    unittest.main()
