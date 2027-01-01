import pytest

pytest.importorskip("sqlglot")

import random
import unittest

try:
    import sqlglot  # noqa: F401
except ImportError:
    sqlglot = None
try:
    import duckdb  # noqa: F401
except ImportError:
    duckdb = None

from fixwitness import pdiff, sqlequiv

S = {"t": {"id": "integer", "code": "text", "key": "text", "name": "text", "x": "integer"}}


def _atoms(old_w: str, new_w: str):
    return pdiff.extract_atoms(
        f"select id from t where {old_w}",
        f"select id from t where {new_w}",
        S,
    )[0]


@unittest.skipIf(sqlglot is None, "sqlglot not installed")
class StringCandidatesTest(unittest.TestCase):
    def test_a_candidates_and_determinism(self):
        vals = pdiff.string_candidates(_atoms("code = 'CLN_404'", "code = 'CLN_404'"))
        for v in ["CLN_404", " CLN_404", "CLN_404 ", "cln_404", "CLN-404", "CLN_40", "CLN_405", "CLN_403", ""]:
            self.assertIn(v, vals)
        self.assertLessEqual(len(vals), 60)
        self.assertEqual(vals, pdiff.string_candidates(_atoms("code = 'CLN_404'", "code = 'CLN_404'")))

    def test_e_unsupported_text_leaf(self):
        _, unres = pdiff.extract_atoms(
            "select id from t where regexp_matches(name, 'a+')",
            "select id from t where regexp_matches(name, 'b+')",
            S,
        )
        self.assertTrue(any(u["reason"] == "text column" for u in unres))


@unittest.skipIf(sqlglot is None or duckdb is None, "sqlglot or duckdb not installed")
class StringDiffTest(unittest.TestCase):
    def test_b_c_d_targets(self):
        tb, _ = pdiff.pdiff_targets("select id from t where code = 'CLN_404'", "select id from t where code like 'CLN_40%'", S)
        b_vals = [t.value for t in tb if t.column == "code"]
        self.assertTrue(any(v != "CLN_404" and str(v).startswith("CLN_40") for v in b_vals))

        tc, _ = pdiff.pdiff_targets("select id from t where key = 'CRYO_7'", "select id from t where key = 'CRYO-7'", S)
        c_vals = [t.value for t in tc if t.column == "key"]
        self.assertIn("CRYO_7", c_vals)
        self.assertIn("CRYO-7", c_vals)

        td, _ = pdiff.pdiff_targets(
            "select id from t where upper(trim(name)) = 'HUB_DEN'",
            "select id from t where upper(name) = 'HUB_DEN'",
            S,
        )
        d_vals = [t.value for t in td if t.column == "name"]
        self.assertTrue(any(v in (" HUB_DEN", "HUB_DEN ") for v in d_vals))

    def test_f_g_end_to_end_and_flag_off(self):
        cases = [
            ("select count(*) as n from t where code = 'CLN_404'", "select count(*) as n from t where code like 'CLN_40%'"),
            ("select count(*) as n from t where key = 'CRYO_7'", "select count(*) as n from t where key = 'CRYO-7'"),
            (
                "select count(*) as n from t where upper(trim(name)) = 'HUB_DEN'",
                "select count(*) as n from t where upper(name) = 'HUB_DEN'",
            ),
        ]
        for old, new in cases:
            rec = sqlequiv.check_equivalence(old, new, S, prove=False, planner=True)
            self.assertEqual(rec["verdict"], "different")
        off = sqlequiv.check_equivalence(cases[1][0], cases[1][1], S, prove=False)
        self.assertNotIn("planner", off)


@unittest.skipIf(sqlglot is None or duckdb is None, "sqlglot or duckdb not installed")
class AggGroupTest(unittest.TestCase):
    def test_e_f_g_p_z(self):
        from fixwitness import planner

        G = {"o": {"g": "integer", "x": "integer", "y": "number"}}
        e_old = "select g from o group by g having sum(x) > 100"
        e_new = "select g from o group by g having sum(x) >= 100"
        te, _ = pdiff.pdiff_targets(e_old, e_new, G)
        self.assertTrue(any(t.agg is not None and t.values and sum(t.values) == 100 for t in te))
        rec = sqlequiv.check_equivalence(e_old, e_new, G, prove=False, planner=True)
        self.assertEqual(rec["verdict"], "different")
        self.assertGreaterEqual(rec["planner"]["pdiff"].get("aggregate_atoms", 0), 2)
        self.assertNotIn("planner", sqlequiv.check_equivalence(e_old, e_new, G, prove=False))
