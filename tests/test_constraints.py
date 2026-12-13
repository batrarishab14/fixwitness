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

    def test_null_in_not_null_is_pass_with_caveat_not_fail(self):
        ddl = "create table t (id integer primary key, v integer not null);"
        old, new = "select id, v from t where v is not null", "select id, v from t"
        self.assertEqual(self.run_check(old, new, ddl, constrained=False)["verdict"], "different")
        rec = self.run_check(old, new, ddl)
        self.assertEqual(rec["verdict"], "equivalent")   # PASS with a caveat (the legal search is large enough to trust)
        self.assertTrue(rec["illegal_counterexample"]["breaks"])
        self.assertEqual(rec["assumed_constraints"], rec["illegal_counterexample"]["breaks"])
        self.assertIn("equivalent on all legal inputs", rec["caveat"])
        self.assertIn("CAVEAT", sqlequiv.render(rec))

    def test_too_small_legal_search_stays_illegal_input(self):
        ddl = "create table t (id integer primary key, v integer not null);"
        old, new = "select id, v from t where v is not null", "select id, v from t"
        saved = sqlequiv.MIN_LEGAL_INPUTS
        sqlequiv.MIN_LEGAL_INPUTS = 10 ** 6
        try:
            rec = self.run_check(old, new, ddl)
        finally:
            sqlequiv.MIN_LEGAL_INPUTS = saved
        self.assertEqual(rec["verdict"], "illegal_input")
        self.assertNotIn("caveat", rec)
        self.assertIn("NOT a pass", sqlequiv.render(rec))

    def test_caveat_pass_exit_status_envelope_and_replay(self):
        import io, json, tempfile, contextlib
        from pathlib import Path
        from fixwitness import cli
        from fixwitness.proofenvelope import add, dispatch_replay
        d = Path(tempfile.mkdtemp())
        (d / "o.sql").write_text("select id, v from t where v is not null")
        (d / "n.sql").write_text("select id, v from t")
        (d / "s.sql").write_text("create table t (id integer primary key, v integer not null);")
        proof = d / "proof.json"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["sql-equiv", str(d / "o.sql"), str(d / "n.sql"), "--schema", str(d / "s.sql"), "--proof", str(proof)])
        self.assertEqual(code, 0)
        self.assertIn("CAVEAT", out.getvalue())
        rec = json.loads(proof.read_text())
        self.assertEqual(rec["envelope"]["verdict"], "PASS")
        self.assertEqual(rec["envelope"]["assumed_constraints"], rec["assumed_constraints"])
        self.assertTrue(rec["envelope"]["caveat"])
        self.assertTrue(dispatch_replay(rec)["reproduced"])
        # tampering with the assumed constraints is detected by replay
        rec["assumed_constraints"] = ["t.zzz NOT NULL"]
        self.assertFalse(sqlequiv.replay_proof(rec)[0])

    def test_verify_and_check_edit_show_caveat(self):
        import io, json, tempfile, contextlib, subprocess
        from pathlib import Path
        from fixwitness import cli, checkedit
        d = Path(tempfile.mkdtemp())
        (d / "o.sql").write_text("select id, v from t where v is not null")
        (d / "n.sql").write_text("select id, v from t")
        (d / "s.sql").write_text("create table t (id integer primary key, v integer not null);")
        proof = d / "p.json"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["verify", str(d / "o.sql"), str(d / "n.sql"), "--schema", str(d / "s.sql"), "--proof", str(proof)])
        self.assertEqual(code, 0)
        self.assertIn("[PASS]", out.getvalue())
        self.assertIn("CAVEAT", out.getvalue())
        rec = json.loads(proof.read_text())
        self.assertEqual(rec["status"], "PASS")
        self.assertEqual(rec["envelope"]["caveat"], rec["caveat"])
        res = checkedit.check_edit(str(d / "n.sql"), before=str(d / "o.sql"), schema=str(d / "s.sql"))
        self.assertEqual(res["status"], "SAME")
        self.assertEqual(res["assumed_constraints"], rec["assumed_constraints"])
        self.assertIn("CAVEAT", checkedit.render(res))
        self.assertEqual(res["envelope"]["caveat"], rec["caveat"])

    def test_pr_comment_shows_caveat(self):
        from fixwitness import prcomment
        import tempfile, json
        from pathlib import Path
        d = Path(tempfile.mkdtemp())
        (d / "proof.json").write_text(json.dumps({"verdict": "PASS", "reasons": [], "differences": [],
                                                  "caveat": "equivalent on all legal inputs; differs only if t.v NOT NULL is violated"}))
        text = prcomment.build(d)
        self.assertIn("**Caveat:**", text)
        self.assertIn("**PASS**", text)

    def test_equivalent_without_caveat_has_no_caveat_fields(self):
        ddl = "create table t (id integer primary key, v integer not null);"
        rec = self.run_check("select id, v + 1 as x from t", "select id, 1 + v as x from t", ddl)
        self.assertNotIn("caveat", rec)
        self.assertNotIn("assumed_constraints", rec)

    def test_duplicate_pk_is_pass_with_caveat(self):
        ddl = "create table t (id integer primary key, v integer);"
        rec = self.run_check("select distinct id from t", "select id from t", ddl)
        self.assertEqual(rec["verdict"], "equivalent")
        self.assertIn("PRIMARY KEY", rec["caveat"])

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
