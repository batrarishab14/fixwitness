"""dbt check: seeds with a reserved-word column load in fixwitness's copy, and a model that could not be run is never
passed over when the change can reach it."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fixwitness import dbtmode

# the data workflow runs these tests from the source tree without installing: the subprocess needs the same path
ENV = dict(os.environ, PYTHONPATH=str(Path(dbtmode.__file__).resolve().parents[1]))

try:
    import duckdb  # noqa: F401
    HAVE_DBT = dbtmode.dbt_available()
except ImportError:
    HAVE_DBT = False
try:
    import yaml
except ImportError:
    yaml = None

PARSER = "Runtime Error in seed s (seeds/s.csv)\n  Parser Error: syntax error at or near \"end\""


def _graph(models=(), depends=None, skipped=None):
    g = dbtmode.Graph(adapter="duckdb")
    g.models = {m: "select 1" for m in models}
    g.paths = {m: f"models/{m}.sql" for m in models}
    g.depends = {m: set(d) for m, d in (depends or {}).items()}
    g.skipped_models = {n: (f"models/{n}.sql", set(d)) for n, d in (skipped or {}).items()}
    return g


class TestUncheckedModels(unittest.TestCase):
    def test_edited_model_that_did_not_compile(self):
        g = _graph(["a", "b"], skipped={"x": []})
        self.assertEqual(dbtmode.unchecked_models(g, g, ["a"], lambda n, o, w: n == "x"), ["x"])

    def test_reader_of_a_changed_model_that_did_not_compile(self):
        g = _graph(["a", "b"], depends={"b": ["a"]}, skipped={"x": ["b"]})
        self.assertEqual(dbtmode.unchecked_models(g, g, ["a"], lambda n, o, w: False), ["x"])

    def test_unrelated_skipped_model_does_not_count(self):
        g = _graph(["a", "b"], skipped={"x": ["b"]})
        self.assertEqual(dbtmode.unchecked_models(g, g, ["a"], lambda n, o, w: False), [])


@unittest.skipUnless(yaml, "needs PyYAML")
class TestSeedAgain(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, True)
        (self.d / "dbt_project.yml").write_text("name: p\nseeds:\n", encoding="utf-8")

    def test_quotes_and_says_so(self):
        notes = []
        with mock.patch.object(dbtmode, "_run") as run:
            dbtmode._seed_again(dbtmode.DbtError(PARSER), "dbt", [], self.d, {}, 10, False, notes)
        self.assertEqual(run.call_count, 1)
        self.assertTrue(yaml.safe_load((self.d / "dbt_project.yml").read_text())["seeds"]["+quote_columns"])
        self.assertIn("quoted", notes[0])

    def test_other_errors_are_raised_unchanged(self):
        err = dbtmode.DbtError("Database Error: connection refused")
        with mock.patch.object(dbtmode, "_run") as run, self.assertRaises(dbtmode.DbtError) as got:
            dbtmode._seed_again(err, "dbt", [], self.d, {}, 10, True, [])
        self.assertIs(got.exception, err)
        run.assert_not_called()

    def test_still_failing_reports_the_last_error_once(self):
        with mock.patch.object(dbtmode, "_run", side_effect=dbtmode.DbtError(PARSER)) as run, \
                self.assertRaises(dbtmode.DbtError):
            dbtmode._seed_again(dbtmode.DbtError(PARSER), "dbt", [], self.d, {}, 10, False, [])
        self.assertEqual(run.call_count, 1)


@unittest.skipUnless(HAVE_DBT and shutil.which("git"), "needs dbt-core, dbt-duckdb and git")
class TestReservedSeedColumnEndToEnd(unittest.TestCase):
    def test_check_reaches_a_verdict(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        (d / "models").mkdir()
        (d / "seeds").mkdir()
        (d / "dbt_project.yml").write_text("name: p\nversion: '1.0.0'\nprofile: p\n", encoding="utf-8")
        (d / "seeds" / "s.csv").write_text("id,end\n1,5\n2,7\n3,9\n", encoding="utf-8")
        model = d / "models" / "m.sql"
        model.write_text("select id, \"end\" as finish from {{ ref('s') }}\n", encoding="utf-8")
        git = ["git", "-C", str(d), "-c", "user.email=t@t", "-c", "user.name=t"]
        for cmd in (["init", "-q"], ["add", "."], ["commit", "-qm", "base"]):
            subprocess.run(git + cmd, check=True)
        model.write_text("select id, \"end\" as finish from {{ ref('s') }} where id > 1\n", encoding="utf-8")
        r = subprocess.run([sys.executable, "-m", "fixwitness", "check", "--base", "HEAD", "--json"], cwd=d, env=ENV,
                           capture_output=True, text=True, timeout=600)
        self.assertIn('"verdict": "FAIL"', r.stdout, r.stdout[-2000:] + r.stderr[-2000:])

    def test_list_order_alone_is_review_not_fail(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        (d / "models").mkdir()
        (d / "seeds").mkdir()
        (d / "dbt_project.yml").write_text("name: p\nversion: '1.0.0'\nprofile: p\n", encoding="utf-8")
        (d / "seeds" / "s.csv").write_text("g,name\n1,b\n1,a\n1,c\n2,z\n2,y\n", encoding="utf-8")
        model = d / "models" / "m.sql"
        model.write_text("select g, string_agg(name, ',') as names from {{ ref('s') }} group by g\n", encoding="utf-8")
        git = ["git", "-C", str(d), "-c", "user.email=t@t", "-c", "user.name=t"]
        for cmd in (["init", "-q"], ["add", "."], ["commit", "-qm", "base"]):
            subprocess.run(git + cmd, check=True)
        model.write_text("select g, string_agg(name, ',') as names from "
                         "(select * from {{ ref('s') }} order by name desc) x group by g\n", encoding="utf-8")
        r = subprocess.run([sys.executable, "-m", "fixwitness", "check", "--base", "HEAD", "--json"], cwd=d, env=ENV,
                           capture_output=True, text=True, timeout=600)
        self.assertIn('"verdict": "REVIEW"', r.stdout, r.stdout[-2000:] + r.stderr[-2000:])
        self.assertIn('LIST_ORDER_ONLY', r.stdout)


if __name__ == "__main__":
    unittest.main()
