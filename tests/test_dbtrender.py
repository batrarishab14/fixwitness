"""dbt render step: one test per rule. Rendered SQL goes to the existing standalone check; anything unknown is UNSURE."""
import json
import tempfile
import unittest
from unittest import mock
from pathlib import Path

try:
    import jinja2  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

from fixwitness.dbtrender import Project, RenderError, load_graph, render_model, run_dbt_parse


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

    def _write_manifest(self, nodes=None, sources=None) -> Path:
        data = {
            "nodes": nodes or {
                "model.shop.orders": {
                    "unique_id": "model.shop.orders",
                    "resource_type": "model",
                    "name": "orders",
                    "alias": "orders_tbl",
                    "schema": "analytics",
                    "package_name": "shop",
                    "original_file_path": "models/orders.sql",
                    "config": {"enabled": True, "materialized": "table"},
                    "depends_on": {"macros": []},
                },
                "seed.dbt_project_evaluator.dbt_project_evaluator_exceptions": {
                    "unique_id": "seed.dbt_project_evaluator.dbt_project_evaluator_exceptions",
                    "resource_type": "seed",
                    "name": "dbt_project_evaluator_exceptions",
                    "package_name": "dbt_project_evaluator",
                    "original_file_path": "seeds/dbt_project_evaluator_exceptions.csv",
                },
            },
            "sources": sources or {},
        }
        p = self.root / "manifest.json"
        p.write_text(json.dumps(data), encoding="utf-8")
        return p

    def test_load_graph_only_present_keys_and_plain_dicts(self):
        p = self._write_manifest()
        g = load_graph(p)
        self.assertIn("nodes", g)
        self.assertIn("sources", g)
        self.assertNotIn("exposures", g)
        self.assertEqual(g["nodes"]["model.shop.orders"]["config"]["enabled"], True)

    def test_graph_global_and_missing_key_raises(self):
        p = self._write_manifest()
        proj = Project(self.root, manifest=p)
        out = render_model(
            "select '{{ graph.nodes.values() | selectattr(\"resource_type\", \"equalto\", \"seed\") | map(attribute=\"name\") | list | join(\",\") }}'",
            proj,
        )
        self.assertEqual(out, "select 'dbt_project_evaluator_exceptions'")
        with self.assertRaises(RenderError):
            render_model("select {{ graph.exposures }}", proj)

    def test_model_exposes_manifest_node_fields(self):
        p = self._write_manifest()
        proj = Project(self.root, manifest=p)
        self.assertEqual(render_model("select '{{ model.schema }}.{{ model.alias }}'", proj, model_name="orders"),
                         "select 'analytics.orders_tbl'")
        with self.assertRaises(RenderError):
            render_model("select {{ model.nonexistent_field }}", proj, model_name="orders")

    def test_do_extension_and_flags_and_modules_re(self):
        (self.root / "macros" / "extra.sql").write_text(
            "{% macro collect() %}{% set xs = [] %}{% do xs.append(flags.WHICH) %}{% do xs.append(modules.re.sub('a', 'b', 'cat')) %}{{ return(xs | join(',')) }}{% endmacro %}\n"
        )
        proj = Project(self.root)
        self.assertEqual(render_model("select '{{ collect() }}'", proj), "select 'compile,cbt'")

    def test_tojson_fromjson_and_dbt_helpers(self):
        self.assertEqual(render_model("select '{{ tojson({'a': 1}) }}'", self.proj), "select '{\"a\": 1}'")
        self.assertEqual(render_model("select {{ (fromjson('{\"a\": 2}')).a }}", self.proj), "select 2")
        self.assertEqual(render_model("select '{{ dbt.escape_single_quotes(\"o'b\") }}'", self.proj), "select 'o''b'")
        self.assertEqual(render_model("select {{ dbt.replace('a', 'b', 'c') }}", self.proj), "select replace(a, b, c)")

    def test_dict_vars_and_package_scoping(self):
        (self.root / "dbt_project.yml").write_text(
            "name: shop\nvars:\n  x: 1\n  token_costs:\n    and: 0.1\n  shop:\n    x: 9\n"
        )
        proj = Project(self.root)
        self.assertEqual(render_model("select {{ var('x') }}, {{ var('token_costs')['and'] }}", proj), "select 9, 0.1")

    def test_run_query_raises_render_error(self):
        with self.assertRaisesRegex(RenderError, "needs a warehouse"):
            render_model("{% for r in run_query('select 1') %}{{ r }}{% endfor %}", self.proj)

    def test_return_inside_for_loop_in_macro(self):
        (self.root / "macros" / "os.sql").write_text(
            "{% macro is_mac() %}{% for v in graph.get('nodes', {}).values() %}{{ return('\\\\' not in v.get('original_file_path', '')) }}{% endfor %}{{ return(true) }}{% endmacro %}\n"
        )
        proj = Project(self.root, manifest=self._write_manifest())
        self.assertEqual(render_model("select {{ is_mac() }}", proj), "select True")

    def test_run_dbt_parse_monkeypatched(self):
        def fake_fail(cmd, capture_output, text, timeout, check):
            return mock.Mock(returncode=1, stderr="boom " * 80, stdout="")
        with mock.patch("fixwitness.dbtrender.subprocess.run", side_effect=fake_fail):
            with self.assertRaisesRegex(RenderError, "dbt parse failed.*boom"):
                run_dbt_parse(self.root)
        with mock.patch("fixwitness.dbtrender.subprocess.run", side_effect=FileNotFoundError):
            with self.assertRaisesRegex(RenderError, "not installed in this environment"):
                run_dbt_parse(self.root)


if __name__ == "__main__":
    unittest.main()
