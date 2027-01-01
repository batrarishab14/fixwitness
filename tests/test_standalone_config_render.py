import pytest
from fixwitness.standalone import verify_sql, _config_change_note

CFG = "{{ config(materialized='incremental', unique_key='%s', partitions=bq_date_partitions('a','b'), require_partition_filter=true, x=none) }}\n"


def _v(a, b, **kw):
    return verify_sql(a, b, **kw)


@pytest.mark.needs("duckdb", "sqlglot")
def test_config_with_macro_and_lowercase_literals_renders():
    q = CFG % "id" + "select id, x from {{ ref('t') }}"
    r = _v(q, q)
    assert r["verdict"] == "equivalent"
    assert not [n for n in r["notes"] if n.startswith("config changed")]


@pytest.mark.needs("duckdb", "sqlglot")
def test_config_change_is_noted_not_silent():
    body = "select id, x from {{ ref('t') }}"
    r = _v(CFG % "id" + body, CFG % "id2" + body)
    assert r["verdict"] == "equivalent"
    assert any(n.startswith("config changed, not checked: unique_key") and "can change the built table" in n for n in r["notes"])


@pytest.mark.needs("duckdb", "sqlglot")
def test_changed_body_still_differs():
    a = CFG % "id" + "select id, x from {{ ref('t') }} where x > 1"
    b = CFG % "id" + "select id, x from {{ ref('t') }} where x > 2"
    assert _v(a, b)["verdict"] == "different"


def test_true_inside_string_not_corrupted():
    a = "{{ config(tags=['true']) }} select 1 as a"
    b = "{{ config(tags=['false']) }} select 1 as a"
    assert _config_change_note(a, b).startswith("config changed, not checked: tags")


def test_non_config_macros_still_refused():
    r = _v("select {{ unknown_macro() }} as a", "select 1 as a")
    assert r["verdict"] == "unverified"


def test_strip_config_calls_balanced_and_quoted():
    from fixwitness.dbtrender import _strip_config_calls
    t = "{{ config(a=f(')'), b={'k': g(1)}) }}\nselect 1 {{ x }}"
    assert _strip_config_calls(t).strip() == "select 1 {{ x }}"
    assert _strip_config_calls("{{ config( broken }} select 1") == "{{ config( broken }} select 1"


@pytest.mark.needs("duckdb", "jinja2", "sqlglot")
def test_run_started_at_and_modules_pytz_render_with_a_project(tmp_path):
    (tmp_path / "dbt_project.yml").write_text(
        "name: p\nversion: '1'\nmodel-paths: ['models']\nvars:\n  last_run: '{{ run_started_at.astimezone(modules.pytz.timezone(\"UTC\")) }}'\n")
    (tmp_path / "models").mkdir()
    q = "select id, '{{ var(\"last_run\") }}' as last_run from {{ source('s','t') }} where x > %d"
    r = verify_sql(q % 1, q % 2, project_old=str(tmp_path), project_new=str(tmp_path))
    assert r["verdict"] == "different"


@pytest.mark.needs("duckdb", "jinja2", "sqlglot")
def test_underscore_project_macro_renders(tmp_path):
    (tmp_path / "dbt_project.yml").write_text("name: p\nversion: '1'\nmodel-paths: ['models']\nmacro-paths: ['macros']\n")
    (tmp_path / "macros").mkdir()
    (tmp_path / "macros" / "m.sql").write_text(
        "{% macro _cols(r) %}id, x{% endmacro %}\n{% macro pub(r) %}{{ _cols(r) }}{% endmacro %}\n")
    (tmp_path / "models").mkdir()
    q = "select {{ pub('t') }} from {{ source('s','t') }} where x > %d"
    assert verify_sql(q % 1, q % 2, project_old=str(tmp_path), project_new=str(tmp_path))["verdict"] == "different"
    q2 = "select {{ _cols('t') }} from {{ source('s','t') }} where x > %d"
    assert verify_sql(q2 % 1, q2 % 2, project_old=str(tmp_path), project_new=str(tmp_path))["verdict"] == "different"
