"""Counterexample legality under a dbt project's own tests: check, repair, never change the verdict."""
import importlib.util
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
HAVE = importlib.util.find_spec("duckdb") is not None


def _test(name, table_id, kind, kwargs, where=None):
    cfg = {"where": where} if where else {}
    return {"resource_type": "test", "name": name, "attached_node": table_id, "config": cfg,
            "test_metadata": {"name": kind, "kwargs": kwargs}}


def graph():
    return {"nodes": {
        "model.p.stg_a": {"resource_type": "model", "name": "stg_a"},
        "model.p.stg_b": {"resource_type": "model", "name": "stg_b"},
        "model.p.m": {"resource_type": "model", "name": "m"},
        "test.1": _test("nn_a_id", "model.p.stg_a", "not_null", {"column_name": "id"}),
        "test.2": _test("u_a_id", "model.p.stg_a", "unique", {"column_name": "id"}),
        "test.3": _test("av_a_st", "model.p.stg_a", "accepted_values", {"column_name": "st", "values": ["x", "y"]}),
        "test.4": _test("rel_b_a", "model.p.stg_b", "relationships", {"column_name": "a_id", "to": "ref('stg_a')", "field": "id"}),
        "test.5": _test("filtered", "model.p.stg_a", "not_null", {"column_name": "st"}, where="id > 1"),
    }, "sources": {}}


def rec(rows_a, rows_b="", old="select id, st from stg_a", new="select id, st, 1 as k from stg_a"):
    script = ('CREATE TABLE stg_a ("id" BIGINT, "st" VARCHAR);\n' + rows_a +
              '\nCREATE TABLE stg_b ("a_id" BIGINT);\n' + rows_b +
              f"\nCREATE VIEW old_query AS {old};\nCREATE VIEW new_query AS {new};\n")
    return {"status": "FAIL_DIVERGENCE", "verdict": "different", "repro_sql": script}


@unittest.skipUnless(HAVE, "needs duckdb")
class Legality(unittest.TestCase):
    def test_rules_skip_where_tests_and_say_so(self):
        from fixwitness import legality
        rules, skipped = legality.project_rules(graph())
        self.assertEqual(sorted(r["kind"] for r in rules), ["accepted_values", "not_null", "relationships", "unique"])
        self.assertTrue(any("filtered" in s for s in skipped))

    def test_passing_witness_is_labelled_passes_tests_and_untouched(self):
        from fixwitness import legality
        r = rec("INSERT INTO stg_a VALUES (1, 'x');", "INSERT INTO stg_b VALUES (1);")
        before = r["repro_sql"]
        out = legality.annotate(r, graph(), "m")
        self.assertEqual(out["witness_legality"]["status"], "passes_tests")
        self.assertEqual(out["repro_sql"], before)
        self.assertEqual(out["status"], "FAIL_DIVERGENCE")

    def test_illegal_witness_is_repaired_and_still_differs(self):
        from fixwitness import legality
        r = rec("INSERT INTO stg_a VALUES (NULL, 'z');\nINSERT INTO stg_a VALUES (2, 'x');\nINSERT INTO stg_a VALUES (2, 'y');",
                "INSERT INTO stg_b VALUES (9);")
        out = legality.annotate(r, graph(), "m")
        w = out["witness_legality"]
        self.assertEqual(w["status"], "repaired", w)
        self.assertTrue(w["repairs"])
        self.assertIn("witness_legality_original_repro_sql", out)
        import duckdb
        con = duckdb.connect(":memory:")
        con.execute(out["repro_sql"])
        self.assertNotEqual(len(con.execute("describe old_query").fetchall()), len(con.execute("describe new_query").fetchall()))
        self.assertEqual(con.execute("select count(*) from stg_a where id is null").fetchone()[0], 0)
        self.assertEqual(con.execute("select count(*) from stg_b where a_id not in (select id from stg_a)").fetchone()[0], 0)

    def test_difference_that_needs_an_illegal_input_is_reported_not_hidden(self):
        from fixwitness import legality
        # the two queries differ only on NULL ids; repairing the NULL id removes the difference
        r = rec("INSERT INTO stg_a VALUES (NULL, 'x');", old="select id from stg_a", new="select id from stg_a where id is not null")
        out = legality.annotate(r, graph(), "m")
        self.assertEqual(out["witness_legality"]["status"], "violates")
        self.assertIn("no legal witness", out["witness_legality"]["reason"])
        self.assertEqual(out["status"], "FAIL_DIVERGENCE")

    def test_no_graph_is_unchecked_and_other_statuses_are_left_alone(self):
        from fixwitness import legality
        out = legality.annotate(rec("INSERT INTO stg_a VALUES (1, 'x');"), None, "m")
        self.assertEqual(out["witness_legality"]["status"], "unchecked")
        passed = {"status": "PASS", "repro_sql": "x"}
        self.assertNotIn("witness_legality", legality.annotate(passed, graph(), "m"))

    def test_broken_script_never_breaks_the_verdict(self):
        from fixwitness import legality
        out = legality.annotate({"status": "FAIL_DIVERGENCE", "repro_sql": "NOT SQL"}, graph(), "m")
        self.assertEqual(out["witness_legality"]["status"], "unchecked")
        self.assertEqual(out["status"], "FAIL_DIVERGENCE")


if __name__ == "__main__":
    unittest.main()
