"""Regression tests."""
import tempfile
import unittest
from pathlib import Path

from fixwitness import dbtrender as d

try:
    import jinja2  # noqa: F401
    import yaml  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False


@unittest.skipUnless(HAVE, "needs jinja2 and PyYAML")
class DbtRenderBlockers19Dec(unittest.TestCase):
    def test_dbt_concat_joins_with_double_pipe(self):
        out = d.render_model("select {{ dbt.concat([\"'a'\", 'b', \"'c'\"]) }} as x", d.Project(None), "m")
        self.assertEqual(out, "select 'a' || b || 'c' as x")

    def test_dbt_concat_rejects_non_list(self):
        with self.assertRaises(d.RenderError):
            d.render_model("select {{ dbt.concat('a') }}", d.Project(None), "m")

    def test_dbt_current_timestamp_is_now_on_duckdb(self):
        out = d.render_model("select {{ dbt.current_timestamp() }} as t", d.Project(None), "m")
        self.assertEqual(out, "select now() as t")

    def test_jinja_valued_var_is_rendered(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "dbt_project.yml").write_text(
                "name: 'proj'\nvars:\n  threshold: \"{{ 5 if target.type not in ['athena', 'trino'] else 4 }}\"\n"
            )
            out = d.render_model("select 1 where distance > {{ var('threshold') }}", d.Project(tmp), "m")
        self.assertEqual(out, "select 1 where distance > 5")


if __name__ == "__main__":
    unittest.main()
