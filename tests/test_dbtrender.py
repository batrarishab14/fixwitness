"""dbt render step: one test per rule. Rendered SQL goes to the existing standalone check; anything unknown is UNSURE."""
import pytest

from fixwitness import dbtrender
from fixwitness.dbtrender import Project, RenderError, render_model
from fixwitness.standalone import verify_sql


@pytest.fixture
def proj(tmp_path):
    (tmp_path / "macros").mkdir()
    (tmp_path / "dbt_project.yml").write_text("name: shop\nvars:\n  min_qty: 2\n")
    (tmp_path / "macros" / "m.sql").write_text(
        "{% macro twice(x) %}{{ return(x ~ ' * 2') }}{% endmacro %}\n"
        "{% macro default__pick(c) %}{{ twice(c) }}{% endmacro %}\n"
        "{% macro pick(c) %}{{ return(adapter.dispatch('pick')(c)) }}{% endmacro %}\n")
    return Project(tmp_path)


def test_ref_and_source_become_table_names(proj):
    assert render_model("select * from {{ ref('orders') }} join {{ source('raw', 'items') }}", proj) == "select * from orders join items"


def test_config_and_literal_vars(proj):
    out = render_model("{{ config(materialized='table') }}select 1 from t where q >= {{ var('min_qty') }} and z = {{ var('z', 7) }}", proj)
    assert out == "select 1 from t where q >= 2 and z = 7"


def test_var_without_value_is_an_error(proj):
    with pytest.raises(RenderError, match="no value"):
        render_model("select {{ var('nope') }}", proj)


def test_if_on_project_var_and_literal(proj):
    assert render_model("select {% if var('min_qty') > 1 %}1{% else %}2{% endif %}", proj) == "select 1"


def test_project_macros_dispatch_and_return(proj):
    assert render_model("select {{ shop.twice('a') }}, {{ pick('b') }} from t", proj) == "select a * 2, b * 2 from t"


def test_builtin_type_macros(proj):
    assert render_model("select cast(a as {{ dbt.type_int() }}) from t", proj) == "select cast(a as INTEGER) from t"


@pytest.mark.parametrize("sql", ["select {{ dbt_utils.star(ref('t')) }}", "select {{ unknown_macro() }}",
                                 "select {{ target.name }}", "select {{ graph.nodes }}"])
def test_unknown_names_are_errors_never_guessed(proj, sql):
    with pytest.raises(RenderError):
        render_model(sql, proj)


def test_macro_definition_file_is_not_a_model(proj):
    with pytest.raises(RenderError, match="macro definition"):
        render_model("{% macro m() %}select 1{% endmacro %}", proj)


def test_plain_sql_is_unchanged(proj):
    assert render_model("select 1 as a\n", proj) == "select 1 as a\n"


def test_verify_sql_renders_then_checks(tmp_path, proj):
    old = "select id, {{ pick('qty') }} as q from {{ ref('orders') }}"
    new = "select id, qty + qty as q from orders"
    rec = verify_sql(old, new, project_old=str(proj.root), project_new=str(proj.root))
    assert rec["status"] in ("PASS", "FAIL_DIVERGENCE")      # it ran (the rewrite is equivalent for non-null ints)
    assert any("render step" in n for n in rec.get("notes", []))


def test_verify_sql_unknown_macro_is_unsure_with_reason(proj):
    rec = verify_sql("select {{ dbt_utils.star(ref('t')) }} from t", "select a from t", project_old=str(proj.root))
    assert rec["status"] == "UNSURE" and "render step" in rec["detail"]
    assert any(b["stage"] == "render" for b in rec["blockers"])


def test_no_jinja_text_never_reaches_the_check(proj):
    with pytest.raises(RenderError):
        render_model("select 1 {{ '{{' }} x", proj)
