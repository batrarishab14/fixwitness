"""adapter.get_columns_in_relation answers only from declared facts (yml columns, schema, catalog, passthrough)."""
import json

import pytest
pytest.importorskip("sqlglot")

from fixwitness import dbtproject
from fixwitness.dbtrender import Project, RenderError, render_model

FILL = """{% macro fill(src, want) %}{% for c in want %}{% if c in (src | map(attribute='name') | list) %}{{ c }}{% else %}cast(null as varchar) as {{ c }}{% endif %}{% if not loop.last %}, {% endif %}{% endfor %}{% endmacro %}"""
USE = "select {{ fill(adapter.get_columns_in_relation(source('s','t')), ['a','b']) }} from {{ source('s','t') }}"


def _m(src_cols=None, tmp_raw="select * from {{ source('s','t') }}", mat="view"):
    src = {"name": "t", "source_name": "s", "relation_name": '"db"."s"."t"', "resource_type": "source"}
    if src_cols is not None:
        src["columns"] = {c: {"name": c, "data_type": "varchar"} for c in src_cols}
    return {"metadata": {"project_name": "p"}, "sources": {"source.p.s.t": src},
            "nodes": {"model.p.tmp": {"resource_type": "model", "name": "tmp", "package_name": "p", "relation_name": '"db"."s"."tmp"',
                                       "raw_code": tmp_raw, "config": {"materialized": mat}}},
            "macros": {"macro.p.fill": {"name": "fill", "package_name": "p", "macro_sql": FILL}}}


def test_declared_source_columns_resolve():
    out = render_model(USE, Project(None, manifest=_m(["a"])))
    assert out == 'select a, cast(null as varchar) as b from "db"."s"."t"'


def test_undeclared_relation_raises():
    with pytest.raises(RenderError, match="are not declared"):
        render_model(USE, Project(None, manifest=_m()))


def test_empty_declaration_is_not_declared():
    with pytest.raises(RenderError, match="are not declared"):
        render_model(USE, Project(None, manifest=_m([])))


def test_passthrough_tmp_model_resolves_through_source():
    m = _m(["a", "b"])
    out = render_model("select {{ fill(adapter.get_columns_in_relation(ref('tmp')), ['a','c']) }} from x", Project(None, manifest=m))
    assert out.startswith("select a, cast(null as varchar) as c")


def test_passthrough_cycle_does_not_hang():
    m = _m()
    m["nodes"]["model.p.tmp"]["raw_code"] = "select * from {{ ref('tmp') }}"
    with pytest.raises(RenderError, match="are not declared"):
        render_model("{{ adapter.get_columns_in_relation(ref('tmp')) }}", Project(None, manifest=m))


def test_explicit_select_list_is_read_names_only():
    """Names come from the select list; types stay undeclared, so asking for a type is an error, not a guess."""
    m = _m(["a"], tmp_raw="select a, 1 as z from {{ source('s','t') }}")
    out = render_model("{% for c in adapter.get_columns_in_relation(ref('tmp')) %}{{ c.name }},{% endfor %}", Project(None, manifest=m))
    assert out == "a,z,"
    with pytest.raises(RenderError, match="type of column a is not declared"):
        render_model("{% for c in adapter.get_columns_in_relation(ref('tmp')) %}{{ c.is_string() }}{% endfor %}", Project(None, manifest=m))


def test_star_with_a_join_is_not_guessed():
    m = _m(["a"], tmp_raw="select * from {{ source('s','t') }} x join other y using (a)")
    with pytest.raises(RenderError, match="are not declared"):
        render_model("{{ adapter.get_columns_in_relation(ref('tmp')) }}", Project(None, manifest=m))


def test_columns_by_relation_argument():
    p = Project(None, manifest=_m(), columns_by_relation={"t": [{"name": "a", "data_type": "int"}, {"name": "b", "data_type": "text"}]})
    assert render_model(USE, p) == 'select a, b from "db"."s"."t"'


def test_old_new_columns_render_differently():
    o = render_model(USE, Project(None, manifest=_m(["a"])))
    n = render_model(USE, Project(None, manifest=_m(["a", "b"])))
    assert o != n


def test_schema_file_feeds_dbt_impact_projects(tmp_path):
    sch = tmp_path / "schema.json"
    sch.write_text(json.dumps({"t": {"a": "int", "b": "varchar"}}))
    cols = dbtproject._declared_columns(sch.read_text(), "duckdb")
    assert [c["name"] for c in cols["t"]] == ["a", "b"]
    manifest = _m()
    manifest["nodes"]["model.p.m"] = {"resource_type": "model", "name": "m", "package_name": "p", "raw_code": USE, "config": {}}
    r, failed, names = dbtproject._render_manifest_models(manifest, None, "duckdb", cols)
    assert "m" in names and "m" not in failed
    r2, failed2, _ = dbtproject._render_manifest_models(manifest, None, "duckdb", None)
    assert "m" in failed2 and "are not declared" in failed2["m"]
