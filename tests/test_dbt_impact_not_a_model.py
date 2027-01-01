"""A change no compiled model shows must not read as SAME, and compile-only SQL must not read as a difference."""
import pytest

pytest.importorskip("sqlglot")

from fixwitness.dbtimpact import dbt_impact


def _manifest(test_sql="select 1", macro_sql="{% macro m() %}1{% endmacro %}", used=True, model_sql="select 1 as a",
              raw="select 1 as a"):
    return {
        "metadata": {"adapter_type": "duckdb", "project_name": "p"},
        "nodes": {
            "model.p.x": {"resource_type": "model", "name": "x", "config": {"materialized": "table"},
                          "compiled_code": model_sql, "raw_code": raw, "original_file_path": "models/x.sql",
                          "relation_name": '"db"."main"."x"',
                          "depends_on": {"nodes": [], "macros": ["macro.p.m"] if used else []}},
            "test.p.t": {"resource_type": "test", "name": "t", "compiled_code": test_sql,
                         "depends_on": {"nodes": ["model.p.x"], "macros": []}},
        },
        "macros": {"macro.p.m": {"name": "m", "macro_sql": macro_sql, "depends_on": {"macros": []}}},
    }


def test_changed_test_sql_is_unverified():
    res = dbt_impact(_manifest(), _manifest(test_sql="select 2"))
    assert res["status"] == "UNVERIFIED" and "test t" in res["reason"]


def test_changed_macro_nothing_calls_is_unverified():
    res = dbt_impact(_manifest(used=False), _manifest(used=False, macro_sql="{% macro m() %}2{% endmacro %}"))
    assert res["status"] == "UNVERIFIED" and "macro m" in res["reason"]


def test_refactored_macro_that_is_used_and_compiles_the_same_stays_same():
    res = dbt_impact(_manifest(), _manifest(macro_sql="{% macro m() %}{{ 1 }}{% endmacro %}"))
    assert res["status"] == "SAME"


def test_change_to_a_flags_which_model_gives_no_verdict():
    old = _manifest(model_sql="select 1 as a", raw="{% if flags.WHICH == 'run' %}{% endif %}select 1 as a")
    new = _manifest(model_sql="select 2 as a", raw="{% if flags.WHICH == 'run' %}{% endif %}select 2 as a")
    res = dbt_impact(old, new)
    assert res["status"] == "UNVERIFIED"
    assert [m["reason_code"] for m in res["models"]] == ["COMMAND_DEPENDENT"]
