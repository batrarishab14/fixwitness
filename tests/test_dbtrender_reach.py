"""Real-manifest reach: dbt.* shims, root-package dispatch, dbt_version, target_info (hand-built manifests, no dbt)."""
import pytest

from fixwitness import dbtshims
from fixwitness.dbtrender import Project, RenderError, render_model


def _manifest(extra=None, project="myproj"):
    macros = {}
    for n in ("date_trunc", "dateadd", "datediff", "hash", "date_spine"):
        macros[f"macro.dbt.{n}"] = {"name": n, "package_name": "dbt", "macro_sql": "{% macro " + n + "(a) %}WRONG{% endmacro %}"}
    macros.update(extra or {})
    return {"metadata": {"project_name": project}, "macros": macros, "nodes": {}}


def _force(monkeypatch, names=("dbt.date_trunc", "dbt.dateadd", "dbt.hash", "dbt.type_string", "dbt.datediff", "dbt.date_spine")):
    monkeypatch.setattr(dbtshims, "active", lambda n: n in names)


@pytest.mark.needs("jinja2")
@pytest.mark.parametrize("text,frag", [
    ("{{ dbt.date_trunc('month', 'd') }}", "date_trunc('month', d)"),
    ("{{ dbt.dateadd('day', 1, 'd') }}", "interval 1 day"),
    ("{{ dbt.hash('x') }}", "md5("),
    ("{{ dbt.datediff('a', 'b', 'day') }}", "date_diff"),
    ("{{ dbt.date_spine('day', \"cast('2024-01-01' as date)\", \"cast('2024-01-03' as date)\") }}", "rawdata"),
])
def test_dbt_namespace_renders_with_manifest(monkeypatch, text, frag):
    _force(monkeypatch)
    assert frag in render_model("select " + text, Project(None, manifest=_manifest()))
    assert frag in render_model("select " + text, Project(None))


@pytest.mark.needs("jinja2")
def test_project_macro_does_not_shadow_dbt_namespace(monkeypatch):
    _force(monkeypatch)
    m = _manifest({"macro.myproj.date_trunc": {"name": "date_trunc", "package_name": "myproj",
                                                "macro_sql": "{% macro date_trunc(a, b) %}SHADOW{% endmacro %}"}})
    out = render_model("select {{ dbt.date_trunc('day', 'd') }}", Project(None, manifest=m))
    assert "SHADOW" not in out and "date_trunc('day', d)" in out


@pytest.mark.needs("jinja2")
def test_unverified_shim_stays_off(monkeypatch):
    monkeypatch.setattr(dbtshims, "active", lambda n: False)
    with pytest.raises(RenderError, match="not known without a real dbt run"):
        render_model("select {{ dbt.date_trunc('day', 'd') }}", Project(None, manifest=_manifest()))


@pytest.mark.needs("jinja2")
def test_dispatch_root_package():
    m = _manifest({
        "macro.myproj.default__f": {"name": "default__f", "package_name": "myproj", "macro_sql": "{% macro default__f() %}D{% endmacro %}"},
        "macro.myproj.duckdb__g": {"name": "duckdb__g", "package_name": "myproj", "macro_sql": "{% macro duckdb__g() %}A{% endmacro %}"},
        "macro.myproj.default__g": {"name": "default__g", "package_name": "myproj", "macro_sql": "{% macro default__g() %}D{% endmacro %}"},
    })
    p = Project(None, manifest=m)
    assert render_model("select '{{ adapter.dispatch('f', 'myproj')() }}'", p) == "select 'D'"
    assert render_model("select '{{ adapter.dispatch('g', 'myproj')() }}'", p) == "select 'A'"
    with pytest.raises(RenderError):
        render_model("select '{{ adapter.dispatch('f', 'nope')() }}'", p)


@pytest.mark.needs("jinja2")
def test_dispatch_dbt_package_only_via_shims(monkeypatch):
    _force(monkeypatch)
    p = Project(None, manifest=_manifest())
    assert "date_trunc('day', d)" in render_model("select {{ adapter.dispatch('date_trunc', 'dbt')('day', 'd') }}", p)
    with pytest.raises(RenderError, match="not known"):
        render_model("select {{ adapter.dispatch('nonesuch', 'dbt')() }}", p)


@pytest.mark.needs("jinja2")
def test_dbt_version_and_target_info():
    p = Project(None, manifest=_manifest())
    assert render_model("select '{{ dbt_version }}'", p) == "select '1.12.8'"
    m = _manifest(); m["metadata"]["dbt_version"] = "1.9.0"
    assert render_model("select '{{ dbt_version }}'", Project(None, manifest=m)) == "select '1.9.0'"
    with pytest.raises(RenderError, match="not known"):
        render_model("select '{{ target.schema }}'", p)
    q = Project(None, manifest=_manifest(), target_info={"database": "db", "schema": "sc", "name": "dev"})
    assert render_model("select '{{ target.database }}.{{ target.schema }}.{{ target.name }}'", q) == "select 'db.sc.dev'"
