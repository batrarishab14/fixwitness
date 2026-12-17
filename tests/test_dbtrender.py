"""dbt render step: one test per rule. Rendered SQL goes to the existing standalone check; anything unknown is UNSURE."""
import tempfile
import unittest
from pathlib import Path

try:
    import jinja2  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

from fixwitness.dbtrender import Project, RenderError, render_model


@unittest.skipUnless(HAVE, "needs jinja2")
class DbtRenderTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        (root / "macros").mkdir()
        (root / "dbt_project.yml").write_text("name: shop\nvars:\n  min_qty: 2\n")
        (root / "macros" / "m.sql").write_text(
            "{% macro twice(x) %}{{ return(x ~ ' * 2') }}{% endmacro %}\n"
            "{% macro default__pick(c) %}{{ twice(c) }}{% endmacro %}\n"
            "{% macro pick(c) %}{{ return(adapter.dispatch('pick')(c)) }}{% endmacro %}\n")
        self.root = root
        self.proj = Project(root)

    def test_ref_and_source_become_table_names(self):
        self.assertEqual(render_model("select * from {{ ref('orders') }} join {{ source('raw', 'items') }}", self.proj),
                         "select * from orders join items")

    def test_config_and_literal_vars(self):
        out = render_model("{{ config(materialized='table') }}select 1 from t where q >= {{ var('min_qty') }} and z = {{ var('z', 7) }}", self.proj)
        self.assertEqual(out, "select 1 from t where q >= 2 and z = 7")

    def test_var_without_value_is_an_error(self):
        with self.assertRaisesRegex(RenderError, "no value"):
            render_model("select {{ var('nope') }}", self.proj)

    def test_if_on_project_var_and_literal(self):
        self.assertEqual(render_model("select {% if var('min_qty') > 1 %}1{% else %}2{% endif %}", self.proj), "select 1")

    def test_project_macros_dispatch_and_return(self):
        self.assertEqual(render_model("select {{ shop.twice('a') }}, {{ pick('b') }} from t", self.proj), "select a * 2, b * 2 from t")

    def test_builtin_type_macros(self):
        self.assertEqual(render_model("select cast(a as {{ dbt.type_int() }}) from t", self.proj), "select cast(a as INTEGER) from t")

    def test_unknown_names_are_errors_never_guessed(self):
        for sql in ["select {{ dbt_utils.star(ref('t')) }}", "select {{ unknown_macro() }}",
                    "select {{ target.name }}", "select {{ graph.nodes }}"]:
            with self.subTest(sql=sql), self.assertRaises(RenderError):
                render_model(sql, self.proj)

    def test_macro_definition_file_is_not_a_model(self):
        with self.assertRaisesRegex(RenderError, "macro definition"):
            render_model("{% macro m() %}select 1{% endmacro %}", self.proj)

    def test_plain_sql_is_unchanged(self):
        self.assertEqual(render_model("select 1 as a\n", self.proj), "select 1 as a\n")

    def test_leftover_jinja_token_is_an_error(self):
        with self.assertRaises(RenderError):
            render_model("select 1 {{ '{{' }} x", self.proj)

    def test_verify_sql_renders_then_checks(self):
        try:
            import duckdb, sqlglot  # noqa: F401,E401
        except ImportError:
            self.skipTest("needs sqlglot and duckdb")
        from fixwitness.standalone import verify_sql
        rec = verify_sql("select id, {{ pick('qty') }} as q from {{ ref('orders') }}", "select id, qty + qty as q from orders",
                         project_old=str(self.root), project_new=str(self.root))
        self.assertIn(rec["status"], ("PASS", "FAIL_DIVERGENCE"))
        self.assertTrue(any("render step" in n for n in rec.get("notes", [])))

    def test_verify_sql_unknown_macro_is_unsure_with_reason(self):
        from fixwitness.standalone import verify_sql
        rec = verify_sql("select {{ dbt_utils.star(ref('t')) }} from t", "select a from t", project_old=str(self.root))
        self.assertEqual(rec["status"], "UNSURE")
        self.assertIn("render step", rec["detail"])
        self.assertTrue(any(b["stage"] == "render" for b in rec["blockers"]))


if __name__ == "__main__":
    unittest.main()
