"""dbt unit tests for models whose macros ask the warehouse (columns, queries, dbt's graph): `overrides: macros:` with the
text read out of the compiled SQL, and what is said when that cannot work."""
from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")
pytest.importorskip("duckdb")
pytest.importorskip("sqlglot")

from fixwitness import dbtcheck, dbtoverrides, dbtunit  # noqa: E402

FILL = "{% macro fill(source_columns, staging) %}{% for c in staging %}{% if c in source_columns %}{{ c }}{% else %}null as {{ c }}{% endif %}{% endfor %}{% endmacro %}"
RAW = """{{ config(materialized='table') }}
-- {# a note #}
with base as (select * from {{ ref('stg_tmp') }}),
fields as (
    select
        {{ u.fill(source_columns=adapter.get_columns_in_relation(ref('stg_tmp')), staging=cols()) }}
        {{ u.relation_name('p') }}
        {% if var('extra', []) != [] %}, {{ var('extra') }} as extra_column {% endif %}
    from base
)
select id, amount from fields WHERE"""
COMPILED = """
-- 
with base as (select * from "db"."main"."stg_tmp"),
fields as (
    select
        id, amount
        , 'p' as src
        EXTRA
    from base
)
select id, amount from fields WHERE"""


def _manifest(where="where amount > 0", fields="id, amount", extra="", raw=RAW):
    return {"metadata": {"project_name": "p", "adapter_type": "duckdb"},
            "nodes": {
                "model.p.stg_tmp": {"resource_type": "model", "name": "stg_tmp", "package_name": "p", "relation_name": '"db"."main"."stg_tmp"',
                                    "raw_code": "select * from {{ source('s', 't') }}", "compiled_code": 'select id, amount from "db"."main"."t"',
                                    "depends_on": {"nodes": ["source.p.s.t"]}, "config": {"materialized": "view"}, "path": "stg_tmp.sql"},
                "model.p.stg": {"resource_type": "model", "name": "stg", "package_name": "p", "relation_name": '"db"."main"."stg"',
                                "raw_code": raw.replace("WHERE", where),
                                "compiled_code": COMPILED.replace("WHERE", where).replace("id, amount\n        ,", fields + "\n        ,")
                                .replace("EXTRA", extra),
                                "depends_on": {"nodes": ["model.p.stg_tmp"]}, "config": {"materialized": "table"}, "path": "stg.sql"}},
            "sources": {"source.p.s.t": {"resource_type": "source", "name": "t", "source_name": "s", "relation_name": '"db"."main"."t"',
                                         "columns": {"id": {"name": "id", "data_type": "integer"},
                                                     "amount": {"name": "amount", "data_type": "integer"}}}},
            "macros": {"macro.u.fill": {"macro_sql": FILL, "depends_on": {"macros": []}},
                       "macro.u.relation_name": {"macro_sql": "{% macro relation_name(p) %}, 'p' as src{% endmacro %}", "depends_on": {"macros": []}},
                       "macro.p.asks": {"macro_sql": "{% macro asks() %}{% do run_query('x') %}{% endmacro %}", "depends_on": {"macros": []}},
                       "macro.p.wraps": {"macro_sql": "{% macro wraps() %}{{ asks() }}{% endmacro %}", "depends_on": {"macros": ["macro.p.asks"]}},
                       "macro.p.plain": {"macro_sql": "{% macro plain() %}1{% endmacro %}", "depends_on": {"macros": []}}}}


def _node(m):
    return m["nodes"]["model.p.stg"]


def _plans(m0, m1):
    return dbtoverrides.plans(_node(m0), _node(m1), m0, m1, {n["relation_name"] for n in m0["nodes"].values()})


def test_macros_that_ask_are_found_through_other_macros():
    assert dbtoverrides.asking_macros(_manifest()) == {"macro.p.asks", "macro.p.wraps"}


def test_text_of_the_macro_is_read_from_the_compiled_sql_and_shared_with_its_neighbour():
    m0, m1 = _manifest(), _manifest("where amount > 1")
    p, = _plans(m0, m1)
    assert not p.changed
    assert " ".join(p.macros["u.fill"].split()) == "id, amount , 'p' as src" and p.macros["u.relation_name"] == ""
    assert " ".join(p.old_sql.split()) == " ".join(_node(m0)["compiled_code"].split())


def test_a_condition_after_the_macro_keeps_its_own_text():
    m = _manifest(extra=", more as extra_column")
    p, = _plans(m, m)
    assert "more" not in p.macros["u.fill"]


def test_no_override_when_no_macro_asks():
    m = _manifest(raw="select id, amount from {{ ref('stg_tmp') }} WHERE")
    assert _plans(m, m) == []


def test_changed_text_gives_both_texts_to_try():
    m0, m1 = _manifest(), _manifest(fields="id, amount + 1 as amount")
    ps = _plans(m0, m1)
    assert [p.changed for p in ps] == [True, True]
    assert "+ 1" in ps[0].macros["u.fill"] and "+ 1" in ps[0].old_sql and "+ 1" not in ps[1].new_sql


def test_a_macro_that_picks_the_table_cannot_be_pinned():
    raw = "{{ wraps() }}"
    m = _manifest(raw=raw)
    _node(m)["compiled_code"] = 'select * from "db"."main"."stg_tmp"'
    with pytest.raises(dbtoverrides.CannotPlan, match="picks the warehouse table"):
        _plans(m, m)


def test_a_macro_inside_a_loop_or_condition_is_refused():
    raw = "select {% for x in [1, 2] %}{{ wraps() }},{% endfor %} 1 as one from {{ ref('stg_tmp') }}"
    m = _manifest(raw=raw)
    _node(m)["compiled_code"] = 'select 5,5, 1 as one from "db"."main"."stg_tmp"'
    # a loop body is not read at all, so the call is not seen: nothing is pinned
    assert _plans(m, m) == []
    m = _manifest(raw="select {% if x %}{{ wraps() }} as a,{% endif %} 1 as one from {{ ref('stg_tmp') }}")
    _node(m)["compiled_code"] = 'select 5 as a, 1 as one from "db"."main"."stg_tmp"'
    with pytest.raises(dbtoverrides.CannotPlan, match="condition"):
        _plans(m, m)


def _check(tmp_path, m0, m1):
    (tmp_path / "old.json").write_text(json.dumps(m0))
    (tmp_path / "new.json").write_text(json.dumps(m1))
    res = dbtcheck.check(tmp_path, base_manifest=tmp_path / "old.json", manifest=tmp_path / "new.json", unit_tests=tmp_path / "ut")
    return {r["model"]: r for r in res["models"]}["stg"]


def test_unit_test_carries_the_overrides(tmp_path):
    row = _check(tmp_path, _manifest(), _manifest("where amount > 1"))
    t = yaml.safe_load(Path(row["unit_test"]).read_text())["unit_tests"][0]
    assert "id, amount" in t["overrides"]["macros"]["u.fill"]


def test_edit_inside_and_outside_the_macro_text(tmp_path):
    """The macro lists one more column and the filter changes: pinned to one text, the filter still shows."""
    row = _check(tmp_path, _manifest(), _manifest("where amount > 1", fields="id, amount, 7 as extra"))
    t = yaml.safe_load(Path(row["unit_test"]).read_text())["unit_tests"][0]
    assert "7 as extra" in t["overrides"]["macros"]["u.fill"]
    assert t["given"][0]["rows"]


def test_edit_only_in_the_columns_the_macro_lists_says_so(tmp_path):
    row = _check(tmp_path, _manifest(), _manifest(fields="id, amount + 1 as amount"))
    assert row["answer"] == "different" and "unit_test" not in row
    assert "u.fill" in row["unit_test_skipped"]


def test_only_added_columns_are_compared_as_sql(tmp_path):
    m0, m1 = _manifest(raw="select id from {{ ref('stg_tmp') }}"), _manifest(raw="select id, 5 as five from {{ ref('stg_tmp') }}")
    _node(m0)["compiled_code"] = 'select id from "db"."main"."stg_tmp"'
    _node(m1)["compiled_code"] = 'select id, 5 as five from "db"."main"."stg_tmp"'
    row = _check(tmp_path, m0, m1)
    t = yaml.safe_load(Path(row["unit_test"]).read_text())["unit_tests"][0]
    assert t["expect"]["format"] == "sql" and 'as "id"' in t["expect"]["rows"] and "five" in t["description"]


def test_incremental_branch_is_pinned():
    m0, m1 = _manifest(), _manifest()
    for m in (m0, m1):
        _node(m)["raw_code"] = "select id from {{ ref('stg_tmp') }} {% if is_incremental() %} where id > (select max(id) from {{ this }}) {% endif %}"
        _node(m)["compiled_code"] = 'select id from "db"."main"."stg_tmp"'
    inputs: dict = {}
    assert dbtunit._incremental(_node(m0), _node(m1), "stg", inputs) == {"is_incremental": False} and inputs == {}
    for m in (m0, m1):
        _node(m)["compiled_code"] += ' where id > (select max(id) from "db"."main"."stg")'
    assert dbtunit._incremental(_node(m0), _node(m1), "stg", inputs) == {"is_incremental": True} and inputs == {"stg": "this"}
    m1b = copy.deepcopy(m1)
    _node(m1b)["compiled_code"] = 'select id from "db"."main"."stg_tmp"'
    assert isinstance(dbtunit._incremental(_node(m0), _node(m1b), "stg", {}), str)


DBT = os.environ.get("FIXWITNESS_DBT") or shutil.which("dbt")


@pytest.mark.skipif(not DBT, reason="dbt not installed (set FIXWITNESS_DBT to a dbt with dbt-duckdb)")
def test_real_dbt_with_a_macro_that_reads_the_columns(tmp_path):
    """The Fivetran staging pattern: columns listed by a macro from the parent's columns. Real dbt passes the test on the
    old model and fails it on the edit."""
    proj = tmp_path / "p"
    for d in ("models", "seeds", "macros"):
        (proj / d).mkdir(parents=True)
    (proj / "dbt_project.yml").write_text("name: p\nversion: '1.0'\nprofile: p\n")
    (proj / "profiles.yml").write_text(f"p:\n  target: dev\n  outputs:\n    dev: {{type: duckdb, path: '{proj / 'p.duckdb'}'}}\n")
    (proj / "seeds" / "orders.csv").write_text("id,amount\n1,10\n")
    (proj / "macros" / "fill.sql").write_text(
        "{% macro fill(source_columns, wanted) %}{% set have = source_columns | map(attribute='name') | list %}"
        "{% for c in wanted %}{% if c in have %}{{ c }}{% else %}cast(null as integer) as {{ c }}{% endif %}"
        "{{ ', ' if not loop.last }}{% endfor %}{% endmacro %}")
    (proj / "models" / "stg_tmp.sql").write_text("select * from {{ ref('orders') }}")
    model = ("with fields as (\n  select {{ fill(source_columns=adapter.get_columns_in_relation(ref('stg_tmp')), "
             "wanted=['id', 'amount', 'gone']) }}\n  from {{ ref('stg_tmp') }}\n)\nselect id, amount, gone from fields where amount > LIMIT")
    (proj / "models" / "stg.sql").write_text(model.replace("LIMIT", "0"))
    env = dict(os.environ, DBT_PROFILES_DIR=str(proj), DO_NOT_TRACK="1", PATH=str(Path(DBT).parent) + os.pathsep + os.environ["PATH"])

    def dbt(*a):
        return subprocess.run([DBT, *a], capture_output=True, text=True, env=env, cwd=proj)

    for a in (["seed"], ["run"], ["compile", "--target-path", str(tmp_path / "base")]):
        r = dbt(*a)
        assert r.returncode == 0, r.stdout[-2000:]
    (proj / "models" / "stg.sql").write_text(model.replace("LIMIT", "5"))
    p = subprocess.run([sys.executable, "-m", "fixwitness", "dbt-check", "--base-manifest", str(tmp_path / "base" / "manifest.json"), "--json"],
                       cwd=proj, env=env, capture_output=True, text=True)
    assert p.returncode == 1, p.stdout + p.stderr
    row = {r["model"]: r for r in json.loads(p.stdout)["models"]}["stg"]
    shutil.copy(proj / row["unit_test"], proj / "models" / "ut.yml")
    bad = dbt("test", "--select", "test_type:unit")
    assert "actual differs from expected" in bad.stdout.replace("\x1b[32m", "").replace("\x1b[31m", "").replace("\x1b[0m", ""), bad.stdout[-3000:]
    (proj / "models" / "stg.sql").write_text(model.replace("LIMIT", "0"))
    ok = dbt("test", "--select", "test_type:unit")
    assert ok.returncode == 0 and "PASS=1" in ok.stdout, ok.stdout[-3000:]


def test_a_conditional_block_is_known_from_where_it_stands_alone():
    tail = "{% if var('c', []) != [] %}, {% for x in var('c', []) %}{{ x }}{% endfor %}{% endif %}"
    raw = ("with fields as (select {{ u.fill(source_columns=adapter.get_columns_in_relation(ref('stg_tmp'))) }} " + tail
           + " from {{ ref('stg_tmp') }} as base) select id as order_id " + tail + " from fields")
    compiled = 'with fields as (select id, amount , mine from "db"."main"."stg_tmp" as base) select id as order_id , mine from fields'
    assert compiled[slice(*dbtoverrides.spans(raw, compiled, {"u.fill"})["u.fill"][:2])].strip() == "id, amount"


def test_a_macro_that_steers_the_template_is_refused():
    m = _manifest(raw="{% set cols = wraps() %}select {{ cols }} as a from {{ ref('stg_tmp') }}")
    with pytest.raises(dbtoverrides.CannotPlan, match="wraps decides"):
        _plans(m, m)


def test_type_only_edit_is_noticed_only_where_the_engine_refuses_to_mix_types():
    ce = {"tables": {"t": "id\n1\n"}, "old_result": "id\n1\n", "new_result": "id\n1\n"}
    kw = dict(column_types={"id": "integer"}, output_types_new={"id": "text"}, given_types={"t": {"id": "integer"}})
    res = dbtunit.unit_test("m", ce, strict_types=True, **kw)
    t = yaml.safe_load(res["yaml"])["unit_tests"][0]
    assert t["expect"] == {"format": "sql", "rows": "select cast('1' as integer) as \"id\""} and "integer to text" in t["description"]
    assert t["given"][0] == {"input": "ref('t')", "format": "sql", "rows": "select cast('1' as integer) as \"id\""}
    assert "only the type of id (integer to text)" in dbtunit.unit_test("m", ce, **kw)["reason"]


def test_long_model_name_still_fits_a_postgres_name():
    ce = {"tables": {"t": "id\n1\n"}, "old_result": "id\n1\n", "new_result": "id\n2\n"}
    assert len(dbtunit.unit_test("m" * 60, ce)["name"]) <= 63


def test_numbers_are_written_as_postgres_loaded_them(monkeypatch):
    from fixwitness import pgrun
    monkeypatch.setattr(pgrun, "column_type", lambda t, c, k: {"a": "NUMERIC", "b": "numeric(10,2)", "s": "TEXT"}[c])
    rec = {"schema": {"t": {"a": "number", "b": "number", "s": "text"}}}
    assert dbtunit._as_loaded(rec, "t", "a,b,s\n1.0,1.0,1.0\n1e-05,2.5,\n") == "a,b,s\n1,1.0,1.0\n0.00001,2.5,\n"


def test_a_value_recorded_while_compiling_steers_the_template():
    from fixwitness import dbtoverrides
    macro = "{% macro cols() %}{{ return(run_query('select 1')) }}{% endmacro %}"
    manifest = {"macros": {"macro.p.cols": {"macro_sql": macro, "depends_on": {"macros": []}}},
                "metadata": {"project_name": "p", "adapter_type": "duckdb"}}
    node = {"package_name": "p", "raw_code": "{% set c = cols() %}select {% for x in c %}{{ x }}, {% endfor %}1 as one",
            "compiled_code": "select a, 1 as one"}
    with pytest.raises(dbtoverrides.CannotPlan):
        dbtoverrides.plans(node, node, manifest, manifest, set())
    noted = dict(node, fixwitness_returns={"cols": ["a"]})
    assert dbtoverrides.plans(noted, noted, manifest, manifest, set())[0].macros == {"cols": ["a"]}
    other = dict(node, fixwitness_returns={"cols": ["b"]})
    with pytest.raises(dbtoverrides.CannotPlan):
        dbtoverrides.plans(noted, other, manifest, manifest, set())
