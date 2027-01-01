"""Regression: a package macro whose name starts with an underscore (dbt_utils._is_relation, used by star,
get_filtered_columns_in_relation, union_relations) must render, not be refused as an unsafe sandbox attribute."""
import pytest
from fixwitness import dbtrender


@pytest.mark.needs("jinja2")
def test_underscore_package_macro_is_callable(tmp_path):
    macros = tmp_path / "dbt_packages" / "dbt_utils" / "macros"
    macros.mkdir(parents=True)
    (macros / "h.sql").write_text(
        "{% macro _is_relation(obj, macro) %}{% endmacro %}\n"
        "{% macro star(from) %}{%- do dbt_utils._is_relation(from, 'star') -%}select 1 as x{% endmacro %}",
        encoding="utf-8")
    proj = dbtrender.Project(tmp_path)
    assert dbtrender.render_model("{{ dbt_utils.star('t') }}", proj) == "select 1 as x"


@pytest.mark.needs("jinja2")
def test_dunder_attribute_on_package_namespace_still_blocked(tmp_path):
    import pytest
    from jinja2.sandbox import SecurityError
    macros = tmp_path / "dbt_packages" / "dbt_utils" / "macros"
    macros.mkdir(parents=True)
    (macros / "h.sql").write_text("{% macro foo() %}x{% endmacro %}", encoding="utf-8")
    proj = dbtrender.Project(tmp_path)
    with pytest.raises(Exception):
        dbtrender.render_model("{{ dbt_utils.__class__ }}", proj)
