"""Undeclared columns (read from the model's own rendered select list), set_strict, and namespace attributes.
Hand-built manifests; no dbt install, no warehouse."""
import pytest

from fixwitness import dbtrender


def _proj(nodes):
    return dbtrender.Project(None, manifest={"nodes": {f"n{i}": n for i, n in enumerate(nodes)}})


def _model(name, raw, columns=None):
    n = {"resource_type": "model", "name": name, "package_name": "p", "relation_name": f'"db"."main"."{name}"',
         "config": {}, "raw_code": raw}
    if columns:
        n["columns"] = {c: {"name": c} for c in columns}
    return n


USE = "{% for c in adapter.get_columns_in_relation(ref('up')) %}{{ c.name }},{% endfor %}"


@pytest.mark.needs("jinja2", "sqlglot")
def test_columns_from_explicit_select_list():
    proj = _proj([_model("up", "select 1 as a, b, upper(c) as c from t")])
    assert dbtrender.render_model(USE, proj, "m") == "a,b,c,"


@pytest.mark.needs("jinja2")
def test_columns_through_star_over_declared_parent():
    proj = _proj([_model("base", "select 1", columns=["x", "y"]),
                  _model("up", "select * from {{ ref('base') }}")])
    assert dbtrender.render_model(USE, proj, "m") == "x,y,"


@pytest.mark.needs("jinja2")
def test_star_over_join_is_not_guessed():
    proj = _proj([_model("up", "select * from a join b using (id)")])
    with pytest.raises(dbtrender.RenderError, match="not declared"):
        dbtrender.render_model(USE, proj, "m")


@pytest.mark.needs("jinja2")
def test_star_over_undeclared_table_is_not_guessed():
    proj = _proj([_model("up", "select * from raw_tbl")])
    with pytest.raises(dbtrender.RenderError, match="not declared"):
        dbtrender.render_model(USE, proj, "m")


@pytest.mark.needs("jinja2")
def test_cycle_does_not_loop():
    proj = _proj([_model("up", "select * from {{ ref('up') }}")])
    with pytest.raises(dbtrender.RenderError, match="not declared"):
        dbtrender.render_model(USE, proj, "m")


@pytest.mark.needs("jinja2")
def test_set_strict():
    assert dbtrender.render_model("{{ set_strict([1, 1])|length }}", None) == "1"
    with pytest.raises(dbtrender.RenderError, match="iterable"):
        dbtrender.render_model("{{ set_strict(5) }}", None)


@pytest.mark.needs("jinja2")
def test_namespace_underscore_attribute():
    t = "{% set ns = namespace(_is_relation=false) %}{% set ns._is_relation = true %}select {{ ns._is_relation }}"
    assert dbtrender.render_model(t, None) == "select True"


def test_sandbox_still_blocks_dunder_and_private_on_other_objects():
    with pytest.raises(dbtrender.RenderError):
        dbtrender.render_model("{{ ''.__class__ }}", None)
    with pytest.raises(dbtrender.RenderError):
        dbtrender.render_model("{{ target._x }}", None)
