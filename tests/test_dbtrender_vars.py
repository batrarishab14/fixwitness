# Gemini-written (19 Dec 2026, no code run); converted to unittest for CI, which runs `unittest discover`.
import tempfile
import unittest
from pathlib import Path

from fixwitness import dbtrender

try:
    import jinja2  # noqa: F401
    import yaml  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False


@unittest.skipUnless(HAVE, "needs jinja2 and pyyaml (not in CI's bare unit job)")
class DbtVarsTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _write_project(self, text):
        (self.tmp_path / "dbt_project.yml").write_text(text, encoding="utf-8")
        return dbtrender.Project(self.tmp_path)

    def test_dict_var_kept(self):
        project = self._write_project(
            'name: dbt_project_evaluator\nvars:\n  token_costs:\n    "and": 0.1\n    "or": 0.2\n    select: 1\n  threshold: 7\n'
        )
        self.assertEqual(project.vars["token_costs"], {"and": 0.1, "or": 0.2, "select": 1})
        self.assertEqual(project.vars["threshold"], 7)
        out = dbtrender.render_model("select {{ var('token_costs')['and'] }} as c, {{ var('threshold') }} as t", project)
        self.assertIn("0.1", out)
        self.assertIn("7", out)
        self.assertNotIn("{{", out)

    def test_scoped_var_override(self):
        project = self._write_project(
            "name: my_pkg\nvars:\n  my_pkg:\n    threshold: 10\n    only_scoped: scoped_val\n    cfg:\n      a: 2\n"
            "  threshold: 3\n  untouched: keep\n  cfg:\n    a: 1\n    b: 9\n"
        )
        self.assertNotIn("my_pkg", project.vars)
        self.assertEqual(project.vars["threshold"], 10)
        self.assertEqual(project.vars["only_scoped"], "scoped_val")
        self.assertEqual(project.vars["untouched"], "keep")
        self.assertEqual(project.vars["cfg"], {"a": 2})
        out = dbtrender.render_model(
            "select {{ var('threshold') }}, '{{ var(\"only_scoped\") }}', '{{ var(\"untouched\") }}', {{ var('cfg')['a'] }}",
            project,
        )
        self.assertIn("10", out)
        self.assertIn("scoped_val", out)
        self.assertIn("keep", out)
        self.assertIn(", 2", out)
        with self.assertRaises(dbtrender.RenderError):
            dbtrender.render_model("select '{{ var(\"my_pkg\") }}'", project)

    def test_unscoped_dict_var_kept(self):
        project = self._write_project(
            "name: my_pkg\nvars:\n  other_pkg:\n    k: v\n  token_costs:\n    join: 1\n"
        )
        self.assertEqual(project.vars["other_pkg"], {"k": "v"})
        self.assertEqual(project.vars["token_costs"], {"join": 1})
        self.assertNotIn("k", project.vars)
        out = dbtrender.render_model("select '{{ var(\"other_pkg\")[\"k\"] }}'", project)
        self.assertIn("v", out)
        self.assertNotIn("{{", out)

    def test_non_dict_under_project_name_kept(self):
        project = self._write_project("name: my_pkg\nvars:\n  my_pkg: plain_value\n")
        self.assertEqual(project.vars["my_pkg"], "plain_value")
        self.assertIn("plain_value", dbtrender.render_model("select '{{ var(\"my_pkg\") }}'", project))

    def test_run_query_raises_render_error(self):
        with self.assertRaisesRegex(dbtrender.RenderError, "run_query needs a warehouse"):
            dbtrender.render_model("{% set r = run_query('select 1') %}select 1", dbtrender.Project())

    def test_macro_skipping_run_query_renders(self):
        self._write_project("name: my_pkg\n")
        (self.tmp_path / "macros").mkdir()
        (self.tmp_path / "macros" / "maybe_filter.sql").write_text(
            "{% macro maybe_filter(skip=true) %}\n{% if not skip %}\n"
            "{% for row in run_query('select 1') %}and id != {{ row[0] }}{% endfor %}\n"
            "{% endif %}\n{% endmacro %}\n",
            encoding="utf-8",
        )
        project = dbtrender.Project(self.tmp_path)
        out = dbtrender.render_model("select 1 as id where 1 = 1 {{ maybe_filter(true) }}", project)
        self.assertIn("select 1 as id", out.lower())
        self.assertNotIn("run_query", out)
        self.assertNotIn("{{", out)
        self.assertNotIn("{%", out)
        with self.assertRaisesRegex(dbtrender.RenderError, "run_query needs a warehouse"):
            dbtrender.render_model("select 1 as id where 1 = 1 {{ maybe_filter(false) }}", project)


if __name__ == "__main__":
    unittest.main()
