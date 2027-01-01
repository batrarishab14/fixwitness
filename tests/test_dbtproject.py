"""Tests for warehouse-free dbtproject impact, catalog merge, and renderer extensions."""

import pytest

pytest.importorskip("sqlglot")

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fixwitness import dbtimpact, dbtproject, dbtrender

try:
    import duckdb  # noqa: F401
    import jinja2  # noqa: F401
    import sqlglot  # noqa: F401
    import yaml  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False


def _manifest(models, sources=None, seeds=None, macros=None, adapter="duckdb"):
    nodes = {}
    for name, spec in (seeds or {}).items():
        nodes[f"seed.proj.{name}"] = {
            "resource_type": "seed",
            "name": name,
            "relation_name": spec.get("relation_name", f'"main"."{name}"'),
            "original_file_path": f"seeds/{name}.csv",
            "columns": spec.get("columns", {}),
        }
    for name, spec in models.items():
        deps = []
        for d in spec.get("depends_on", []):
            deps.append(f"model.proj.{d}" if d in models else f"source.proj.src.{d}")
        node = {
            "resource_type": "model",
            "name": name,
            "language": spec.get("language", "sql"),
            "relation_name": spec.get("relation_name", f'"main"."{name}"'),
            "original_file_path": f"models/{name}.sql",
            "config": spec.get("config", {"materialized": "view"}),
            "depends_on": {"nodes": deps},
            "raw_code": spec.get("raw_code", ""),
        }
        if "compiled_code" in spec:
            node["compiled_code"] = spec["compiled_code"]
        nodes[f"model.proj.{name}"] = node
    src = {}
    for name, spec in (sources or {}).items():
        src[f"source.proj.src.{name}"] = {
            "source_name": "src",
            "name": name,
            "identifier": spec.get("identifier", name),
            "relation_name": spec.get("relation_name", f'"main"."{name}"'),
            "columns": spec.get("columns", {}),
        }
    return {
        "metadata": {"adapter_type": adapter, "project_name": "proj"},
        "nodes": nodes,
        "sources": src,
        "macros": macros or {},
    }


@unittest.skipUnless(HAVE, "needs duckdb, jinja2, sqlglot, yaml")
class TestDbtProject(unittest.TestCase):
    def test_same_and_differs_verdicts(self):
        m0 = _manifest({"stg": {"raw_code": "select id, amt from {{ source('src', 'events') }}"}}, {"events": {"columns": {"id": {"data_type": "INTEGER"}, "amt": {"data_type": "INTEGER"}}}})
        m1_same = _manifest({"stg": {"raw_code": "select id, amt  from {{ source('src', 'events') }}"}}, {"events": {"columns": {"id": {"data_type": "INTEGER"}, "amt": {"data_type": "INTEGER"}}}})
        res_same = dbtproject.dbt_impact_projects(old_manifest=m0, new_manifest=m1_same, dialect="duckdb")
        self.assertEqual(res_same["status"], "SAME")

        m1_diff = _manifest({"stg": {"raw_code": "select id, amt * 2 as amt from {{ source('src', 'events') }}"}}, {"events": {"columns": {"id": {"data_type": "INTEGER"}, "amt": {"data_type": "INTEGER"}}}})
        res_diff = dbtproject.dbt_impact_projects(old_manifest=m0, new_manifest=m1_diff, dialect="duckdb")
        self.assertEqual(res_diff["status"], "DIFFERS")

    def test_identifier_override_and_source_named_like_model(self):
        m = _manifest(
            {"stg": {"raw_code": "select * from {{ source('src', 'stg') }}", "relation_name": '"main"."stg"'}},
            {"stg": {"identifier": "raw_stg_tbl", "relation_name": '"main"."raw_stg_tbl"'}},
        )
        proj = dbtrender.Project(None, manifest=m, adapter="duckdb")
        sql = dbtrender.render_model("select * from {{ source('src', 'stg') }}", proj, "stg")
        self.assertIn('"main"."raw_stg_tbl"', sql)

    def test_ephemeral_ref_is_inlined_and_change_flows_to_consumer(self):
        # was RENDER_FAILED before reach C; dbt inlines ephemeral models, so a changed one changes its consumer
        m0 = _manifest({"eph": {"raw_code": "select 1 as id", "config": {"materialized": "ephemeral"}}, "m": {"raw_code": "select * from {{ ref('eph') }}", "depends_on": ["eph"]}})
        m1 = _manifest({"eph": {"raw_code": "select 2 as id", "config": {"materialized": "ephemeral"}}, "m": {"raw_code": "select * from {{ ref('eph') }}", "depends_on": ["eph"]}})
        res = dbtproject.dbt_impact_projects(old_manifest=m0, new_manifest=m1, dialect="duckdb")
        self.assertEqual(res["status"], "DIFFERS")

    def test_failing_ephemeral_ref_render_failed(self):
        bad = {"eph": {"raw_code": "select {{ nonesuch() }} as id", "config": {"materialized": "ephemeral"}}, "m": {"raw_code": "select * from {{ ref('eph') }}", "depends_on": ["eph"]}}
        res = dbtproject.dbt_impact_projects(old_manifest=_manifest(bad), new_manifest=_manifest(bad), dialect="duckdb")
        self.assertNotEqual(res["status"], "SAME")
        self.assertTrue(any(r.get("reason_code") == "RENDER_FAILED" for r in res["models"]) or res["status"] == "UNVERIFIED")

    def test_changed_failed_model_not_unchanged(self):
        m0 = _manifest({"m": {"raw_code": "{{ unknown_macro_a() }}"}})
        m1 = _manifest({"m": {"raw_code": "{{ unknown_macro_b() }}"}})
        res = dbtproject.dbt_impact_projects(old_manifest=m0, new_manifest=m1, dialect="duckdb")
        self.assertNotEqual(res["status"], "SAME")

    def test_downstream_of_failed_model_is_render_failed(self):
        m0 = _manifest({"up": {"raw_code": "{{ bad_macro() }}"}, "down": {"raw_code": "select * from {{ ref('up') }}", "depends_on": ["up"]}})
        m1 = _manifest({"up": {"raw_code": "{{ bad_macro_changed() }}"}, "down": {"raw_code": "select * from {{ ref('up') }}", "depends_on": ["up"]}})
        res = dbtproject.dbt_impact_projects(old_manifest=m0, new_manifest=m1, dialect="duckdb")
        by_m = {r["model"]: r for r in res["models"]}
        self.assertEqual(by_m["down"]["status"], "UNVERIFIED")
        self.assertEqual(by_m["down"]["reason_code"], "RENDER_FAILED")

    def test_adapter_unknown(self):
        m = _manifest({"m": {"raw_code": "select 1"}})
        res = dbtproject.dbt_impact_projects(old_manifest=m, new_manifest=m)
        self.assertEqual(res["status"], "UNVERIFIED")
        self.assertEqual(res["reason_code"], "ADAPTER_UNKNOWN")

    def test_parse_deps_and_no_dbt_failures(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p / "dbt_project.yml").write_text("name: demo\nprofile: demo\n")
            (p / "packages.yml").write_text("packages: []\n")
            with mock.patch("subprocess.run", side_effect=FileNotFoundError):
                with self.assertRaises(dbtrender.RenderError) as ctx:
                    dbtproject.parse_project(p)
                self.assertIn("NO_DBT", str(ctx.exception))

            with mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 1, "", "deps err")):
                with self.assertRaises(dbtrender.RenderError) as ctx:
                    dbtproject.parse_project(p)
                self.assertIn("DEPS_FAILED", str(ctx.exception))

            (p / "dbt_packages").mkdir()
            with mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 1, "", "parse err")):
                with self.assertRaises(dbtrender.RenderError) as ctx:
                    dbtproject.parse_project(p)
                self.assertIn("PARSE_FAILED", str(ctx.exception))

    def test_missing_config_key_falsy(self):
        m = _manifest({"m": {"raw_code": "select 1 where {{ 'y' if model.config.snowflake_warehouse else 'n' }} == 'n'", "config": {"materialized": "view"}}})
        proj = dbtrender.Project(None, manifest=m, adapter="duckdb")
        out = dbtrender.render_model(m["nodes"]["model.proj.m"]["raw_code"], proj, "m")
        self.assertIn("== 'n'", out)

    def test_package_macro_and_dispatch(self):
        macros = {
            "macro.dbt_utils.safe_divide": {"package_name": "dbt_utils", "name": "default__safe_divide", "macro_sql": "{% macro default__safe_divide(a, b) %}{{ a }} / nullif({{ b }}, 0){% endmacro %}"},
        }
        m = _manifest({"m": {"raw_code": "select {{ adapter.dispatch('safe_divide', 'dbt_utils')('x', 'y') }}"}}, macros=macros)
        proj = dbtrender.Project(None, manifest=m, adapter="duckdb")
        out = dbtrender.render_model(m["nodes"]["model.proj.m"]["raw_code"], proj, "m")
        self.assertIn("nullif(y, 0)", out)

    def test_catalog_merge_and_old_cli_path(self):
        m = _manifest({"m": {"raw_code": "select * from {{ source('src', 't') }}", "compiled_code": 'select * from "main"."t"', "relation_name": '"main"."t"'}}, {"t": {"relation_name": '"main"."t"', "columns": {"a": {"data_type": "BIGINT"}}}})
        cat = {"sources": {"source.proj.src.t": {"columns": {"a": {"name": "a", "type": "VARCHAR"}, "b": {"name": "b", "type": "UNKNOWN"}, "c": {"name": "c", "data_type": "INTEGER"}}}}}
        merged = dbtproject.merge_catalog(m, cat)
        cols = merged["sources"]["source.proj.src.t"]["columns"]
        self.assertEqual(cols["a"]["data_type"], "BIGINT")
        self.assertEqual(cols["c"]["data_type"], "INTEGER")
        self.assertNotIn("b", cols)  # UNKNOWN type is skipped, not added

        res = dbtimpact.dbt_impact(m, m, dialect="duckdb")
        self.assertEqual(res["status"], "SAME")
