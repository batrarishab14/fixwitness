"""ref() to an ephemeral model renders the way dbt compiles it: `with __dbt__cte__x as (...)` in front of the model."""
import copy

import pytest
pytest.importorskip("sqlglot")

from fixwitness import dbtproject
from fixwitness.dbtrender import Project, RenderError, render_model


def _node(name, raw, mat="ephemeral"):
    return {"resource_type": "model", "name": name, "package_name": "p", "raw_code": raw, "config": {"materialized": mat},
            "relation_name": f'"db"."s"."{name}"', "depends_on": {"nodes": []}}


def _m(*nodes):
    return {"metadata": {"project_name": "p"}, "nodes": {f"model.p.{n['name']}": n for n in nodes}}


def test_single_ephemeral_ref_exact_text():
    m = _m(_node("eph", "{{ config(materialized='ephemeral') }}select 1 as a"))
    out = render_model("select a from {{ ref('eph') }}", Project(None, manifest=m))
    assert out == "with __dbt__cte__eph as (\nselect 1 as a\n)\nselect a from __dbt__cte__eph"


def test_body_starting_with_with_is_merged():
    m = _m(_node("eph", "select 1 as a"))
    out = render_model("with x as (select a from {{ ref('eph') }})\nselect * from x", Project(None, manifest=m))
    assert out == "with __dbt__cte__eph as (\nselect 1 as a\n),\nx as (select a from __dbt__cte__eph)\nselect * from x"


def test_chain_dependencies_first_and_each_once():
    m = _m(_node("b", "select 1 as a"), _node("a", "select a from {{ ref('b') }}"))
    out = render_model("select * from {{ ref('a') }} join {{ ref('b') }} using (a) join {{ ref('a') }} z using (a)",
                       Project(None, manifest=m))
    assert out.count("__dbt__cte__b as (") == 1 and out.count("__dbt__cte__a as (") == 1
    assert out.index("__dbt__cte__b as (") < out.index("__dbt__cte__a as (")


def test_cycle_raises():
    m = _m(_node("a", "select * from {{ ref('b') }}"), _node("b", "select * from {{ ref('a') }}"))
    with pytest.raises(RenderError, match="ephemeral cycle"):
        render_model("select * from {{ ref('a') }}", Project(None, manifest=m))


def test_failing_ephemeral_names_the_model():
    m = _m(_node("eph", "select {{ nonesuch() }}"))
    with pytest.raises(RenderError, match="ephemeral model eph failed to render"):
        render_model("select * from {{ ref('eph') }}", Project(None, manifest=m))


def test_recursive_is_refused():
    m = _m(_node("eph", "with recursive r as (select 1) select * from r"))
    with pytest.raises(RenderError, match="RECURSIVE"):
        render_model("select * from {{ ref('eph') }}", Project(None, manifest=m))


def test_non_ephemeral_unchanged():
    m = _m(_node("t", "select 1", mat="table"))
    assert render_model("select * from {{ ref('t') }}", Project(None, manifest=m)) == 'select * from "db"."s"."t"'


def _impact(old_eph, new_eph):
    def man(eph_sql):
        return _m(_node("eph", eph_sql), _node("consumer", "select a from {{ ref('eph') }}", mat="table"))
    r = dbtproject.dbt_impact_projects(old_manifest=man(old_eph), new_manifest=man(new_eph), dialect="duckdb",
                                         schema_text='{"raw": {"a": "int"}}')
    return {x["model"]: x["status"] for x in r["models"]}, r


def test_end_to_end_literal_change_flows_to_consumer():
    st, r = _impact("select a from raw where a > 1", "select a from raw where a > 2")
    assert st.get("consumer") == "DIFFERS", r


def test_end_to_end_format_only_change_is_same():
    st, r = _impact("select a from raw where a > 1", "SELECT a\nFROM raw\nWHERE a > 1")
    assert st.get("consumer") in ("SAME", None) and "DIFFERS" not in st.values(), r
