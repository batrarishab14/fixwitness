import pytest

pytest.importorskip("sqlglot")

import json
import unittest

try:
    import sqlglot  # noqa: F401
except ImportError:
    sqlglot = None
try:
    import duckdb  # noqa: F401
except ImportError:
    duckdb = None

from fixwitness import pdiff

T = {
    "t": {
        "id": "integer",
        "x": "integer",
        "y": "integer",
        "a": "integer",
        "b": "integer",
        "w": "number",
        "v": "number",
        "ts": "timestamp",
        "d": "date",
        "name": "text",
    }
}


@unittest.skipIf(sqlglot is None, "sqlglot not installed")
class PdiffAtomsTest(unittest.TestCase):
    def test_a1_extract_atoms(self):
        atoms, unres = pdiff.extract_atoms(
            "select id from t where x > 50 and y = 1",
            "select id from t where x > 50 and y = 2",
            T,
        )
        self.assertEqual(len(atoms), 4)
        self.assertEqual({(a.table, a.column) for a in atoms}, {("t", "x"), ("t", "y")})
        self.assertEqual(unres, [])

    def test_a2_two_columns(self):
        atoms, unres = pdiff.extract_atoms(
            "select id from t where a * b >= 1000",
            "select id from t where a * b > 1000",
            T,
        )
        self.assertEqual(atoms, [])
        self.assertEqual(len(unres), 2)
        self.assertTrue(all(u["reason"] == "two columns" for u in unres))

    def test_a3_text_and_subquery(self):
        sql = "select id from t where regexp_matches(name, 'a+') and x in (select x from t)"
        _, unres = pdiff.extract_atoms(sql, sql, T)
        reasons = {u["reason"] for u in unres}
        self.assertIn("text column", reasons)
        self.assertIn("subquery", reasons)

    def test_a4_parse_error(self):
        atoms, unres = pdiff.extract_atoms("select from where ((", "select 1", T)
        self.assertEqual(atoms, [])
        self.assertTrue(any(u["reason"] == "parse error" for u in unres))

    def test_a5_qualified_and_cte(self):
        atoms, _ = pdiff.extract_atoms(
            "with c as (select x from t) select c.x from c where c.x > 5",
            "with c as (select x from t) select c.x from c where c.x >= 5",
            T,
        )
        self.assertEqual(len(atoms), 2)
        self.assertTrue(all((a.table, a.column) == ("t", "x") for a in atoms))

    def test_b1_integer_candidates(self):
        atoms, _ = pdiff.extract_atoms("select id from t where x > 50", "select id from t where x * x > 2500", T)
        vals = pdiff.candidates("integer", atoms)
        for v in (50, 51, 49, -50, -51):
            self.assertIn(v, vals)
        self.assertLessEqual(len(vals), 60)
        self.assertTrue(all(isinstance(v, int) for v in vals))

    def test_b2_number_candidates(self):
        atoms, _ = pdiff.extract_atoms("select id from t where w > 5", "select id from t where cast(w as integer) > 5", T)
        vals = pdiff.candidates("number", atoms)
        self.assertIn(5.01, vals)

    def test_b3_timestamp_candidates(self):
        atoms, _ = pdiff.extract_atoms(
            "select id from t where ts > timestamp '2024-03-31 12:00:00'",
            "select id from t where cast(ts as date) > date '2024-03-31'",
            T,
        )
        vals = pdiff.candidates("timestamp", atoms)
        for v in ("2024-03-31 22:00:00", "2024-03-31 23:59:59", "2024-03-31 12:00:01"):
            self.assertIn(v, vals)

    def test_b4_round_candidates(self):
        atoms, _ = pdiff.extract_atoms("select id from t where round(v, 1) >= 5.0", "select id from t where v >= 5.0", T)
        vals = pdiff.candidates("number", atoms)
        self.assertIn(4.95, vals)

    def test_b5_b6_date_and_determinism(self):
        atoms, _ = pdiff.extract_atoms("select id from t where d >= date '2024-02-15'", "select id from t where d > date '2024-02-15'", T)
        vals1 = pdiff.candidates("date", atoms)
        vals2 = pdiff.candidates("date", atoms)
        for v in ("2024-02-15", "2024-02-14", "2024-02-16", "2024-02-01", "2024-02-29"):
            self.assertIn(v, vals1)
        self.assertEqual(vals1, vals2)


@unittest.skipIf(sqlglot is None or duckdb is None, "sqlglot or duckdb not installed")
class PdiffEvalTest(unittest.TestCase):
    def test_c1_c2_c3(self):
        t1, _ = pdiff.pdiff_targets("select id from t where x > 50", "select id from t where x * x > 2500", T)
        xs = [t.value for t in t1 if t.column == "x"]
        self.assertTrue(xs)
        self.assertTrue(all(v < -50 for v in xs))
        self.assertNotIn(-50, xs)

        t2, _ = pdiff.pdiff_targets("select id from t where x > 50", "select id from t where x >= 50", T)
        self.assertEqual([t.value for t in t2 if t.column == "x"], [50])

        t3, rep3 = pdiff.pdiff_targets("select id from t where x > 50", "select id from t where x >= 51", T)
        self.assertEqual([t.value for t in t3 if t.column == "x"], [])
        self.assertTrue(any(u["reason"].startswith("no discriminating value") for u in rep3["unresolved"]))

    def test_d_e_f_or(self):
        td, _ = pdiff.pdiff_targets("select id from t where w > 5", "select id from t where cast(w as integer) > 5", T)
        self.assertTrue(any(5 < t.value < 6 for t in td if t.column == "w"))

        te, _ = pdiff.pdiff_targets(
            "select id from t where ts > timestamp '2024-03-31 12:00:00'",
            "select id from t where cast(ts as date) > date '2024-03-31'",
            T,
        )
        self.assertTrue(any(str(t.value).startswith("2024-03-31") and str(t.value) > "2024-03-31 12:00:00" for t in te))

        tf, _ = pdiff.pdiff_targets("select id from t where round(v, 1) >= 5.0", "select id from t where v >= 5.0", T)
        self.assertTrue(any(4.949 < float(t.value) < 4.951 for t in tf))

        tor, _ = pdiff.pdiff_targets("select id from t where x > 50 or x < -50", "select id from t where x > 50", T)
        self.assertTrue(any(t.value < -50 for t in tor if t.column == "x"))

    def test_g_end_to_end(self):
        from fixwitness import sqlequiv

        pairs = [
            ("select id from t where x > 50", "select id from t where x * x > 2500", T),
            ("select id from t where w > 5", "select id from t where cast(w as integer) > 5", T),
            (
                "select id from t where ts > timestamp '2024-03-31 12:00:00'",
                "select id from t where cast(ts as date) > date '2024-03-31'",
                T,
            ),
            ("select id from t where round(v, 1) >= 5.0", "select id from t where v >= 5.0", T),
            (
                "select id from t where abs(dec) > 45",
                "select id from t where dec > 45",
                {"t": {"id": "integer", "dec": "number"}},
            ),
        ]
        for old, new, sch in pairs:
            rec = sqlequiv.check_equivalence(old, new, sch, prove=False, planner=True)
            self.assertEqual(rec["verdict"], "different")
        rec0 = sqlequiv.check_equivalence(pairs[0][0], pairs[0][1], T, prove=False, planner=True)
        self.assertGreaterEqual(rec0["planner"]["pdiff"]["targets"], 1)

    def test_h_flag_off(self):
        from fixwitness import sqlequiv

        old, new = "select id from t where x > 50", "select id from t where x * x > 2500"
        rec = sqlequiv.check_equivalence(old, new, T, prove=False)
        self.assertNotIn("planner", rec)
        a = sqlequiv.generate_inputs(T, witness_sqls=(old, new))
        b = sqlequiv.generate_inputs(T, witness_sqls=(old, new), pdiff_report=None)
        self.assertEqual(
            json.dumps([(x.label, x.tables) for x in a], default=str),
            json.dumps([(x.label, x.tables) for x in b], default=str),
        )

    def test_n_parse_error(self):
        tg, rep = pdiff.pdiff_targets("select from where ((", "select 1", T)
        self.assertEqual(tg, [])
        self.assertIn("error", rep)
