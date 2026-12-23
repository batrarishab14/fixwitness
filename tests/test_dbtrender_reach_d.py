"""REACH-D: get_relation from declared relations, target.* from declared values, nested package macros, seed refs,
and the inactive dbt.string_literal shim. Hand-built manifests; no dbt install, no warehouse."""
import pytest

from fixwitness import dbtproject, dbtrender, dbtshims


def _node(name, relation_name, resource_type="model", materialized=None, package="pkg"):
    cfg = {"materialized": materialized} if materialized else {}
    return {"resource_type": resource_type, "name": name, "package_name": package,
            "relation_name": relation_name, "config": cfg}


def _project(nodes):
    return dbtrender.Project(None, manifest={"nodes": {f"n{i}": n for i, n in enumerate(nodes)}})


def test_get_relation_declared_hit_renders_name_and_is_not_none():
    proj = _project([_node("stg_a", '"db"."main"."stg_a"', materialized="table")])
    text = ("{% set r = adapter.get_relation(database='db', schema='main', identifier='stg_a') %}"
            "{% if r is not none %}select {{ r.render() }} as x, '{{ r.is_table }}' as t{% endif %}")
    out = dbtrender.render_model(text, proj, model_name="stg_a")
    assert out == 'select "db"."main"."stg_a" as x, \'True\' as t'


def test_get_relation_is_case_insensitive_and_none_matches_anything():
    proj = _project([_node("stg_a", '"DB"."main"."stg_a"')])
    text = "select '{{ adapter.get_relation(identifier='STG_A') }}' as r"
    assert dbtrender.render_model(text, proj) == "select '\"DB\".\"main\".\"stg_a\"' as r"


def test_get_relation_undeclared_is_named_error_not_none():
    proj = _project([_node("stg_a", '"db"."main"."stg_a"')])
    text = "{% set r = adapter.get_relation(database='db', schema='main', identifier='missing') %}{{ r }}"
    with pytest.raises(dbtrender.RenderError, match="cannot be answered offline"):
        dbtrender.render_model(text, proj)


def test_get_relation_ambiguous_is_named_error():
    proj = _project([_node("a", '"db"."s1"."t"'), _node("b", '"db"."s2"."t"')])
    text = "{{ adapter.get_relation(identifier='t') }}"
    with pytest.raises(dbtrender.RenderError, match="ambiguous"):
        dbtrender.render_model(text, proj)


def test_target_info_from_argument_and_unknown_when_absent():
    proj = dbtrender.Project(None, manifest={"nodes": {}}, target_info={"name": "dev", "schema": "analytics"})
    assert dbtrender.render_model("select '{{ target.name }}.{{ target.schema }}' as t", proj) == "select 'dev.analytics' as t"
    with pytest.raises(dbtrender.RenderError, match="target.database"):
        dbtrender.render_model("select '{{ target.database }}' as t", proj)


def test_profile_target_info_reads_literal_values_only(tmp_path):
    (tmp_path / "dbt_project.yml").write_text("name: p\nprofile: p\n", encoding="utf-8")
    (tmp_path / "profiles.yml").write_text(
        "p:\n  target: dev\n  outputs:\n    dev:\n      type: snowflake\n      database: ANALYTICS\n"
        "      schema: \"{{ env_var('DBT_SCHEMA') }}\"\n", encoding="utf-8")
    info = dbtproject._profile_target_info(tmp_path)
    assert info == {"name": "dev", "database": "ANALYTICS"}


def test_profile_target_info_none_without_profile(tmp_path):
    assert dbtproject._profile_target_info(tmp_path) is None


def test_string_literal_shim_off_by_default_and_renders_when_forced():
    assert not dbtshims.active("dbt.string_literal")
    proj = dbtrender.Project(None, manifest={"nodes": {}})
    with pytest.raises(dbtrender.RenderError):
        dbtrender.render_model("select {{ dbt.string_literal('a') }}", proj)
    assert dbtrender.render_model("select {{ dbt.string_literal('a') }}", proj, force_shims=True) == "select 'a'"


def test_nested_package_macros_found_and_flat_wins(tmp_path):
    nested = tmp_path / "dbt_packages" / "a" / "dbt_packages" / "dbt_utils" / "macros"
    nested.mkdir(parents=True)
    (nested / "x.sql").write_text("{% macro foo() %}nested{% endmacro %}\n{% macro only_nested() %}yes{% endmacro %}\n",
                                  encoding="utf-8")
    flat = tmp_path / "dbt_packages" / "dbt_utils" / "macros"
    flat.mkdir(parents=True)
    (flat / "x.sql").write_text("{% macro foo() %}flat{% endmacro %}\n", encoding="utf-8")
    proj = dbtrender.Project(tmp_path)
    assert dbtrender.render_model("select {{ dbt_utils.foo() }}, {{ dbt_utils.only_nested() }}", proj) == \
        "select flat, yes"


def test_nested_package_without_flat_copy_is_used(tmp_path):
    macros = tmp_path / "dbt_packages" / "fivetran_utils" / "dbt_packages" / "dbt_utils" / "macros"
    macros.mkdir(parents=True)
    (macros / "y.sql").write_text("{% macro bar() %}deep{% endmacro %}", encoding="utf-8")
    proj = dbtrender.Project(tmp_path)
    assert dbtrender.render_model("select {{ dbt_utils.bar() }}", proj) == "select deep"


def test_seed_is_a_valid_ref_target():
    proj = _project([_node("raw_customers", '"db"."main"."raw_customers"', resource_type="seed")])
    assert dbtrender.render_model("select * from {{ ref('raw_customers') }}", proj) == \
        'select * from "db"."main"."raw_customers"'


def test_missing_ref_message_names_the_cause():
    proj = _project([_node("a", '"db"."main"."a"')])
    with pytest.raises(dbtrender.RenderError, match="not found in manifest: no model, seed or snapshot"):
        dbtrender.render_model("select * from {{ ref('dbt_project_evaluator_exceptions') }}", proj)
