from fixwitness.dbtmode import command_dependent_source

MACROS = {
    "macro.p.outer": {"macro_sql": "{{ inner() }}", "depends_on": {"macros": ["macro.p.inner"]}},
    "macro.p.inner": {"macro_sql": "{% if flags.WHICH == 'run' %}x{% endif %}", "depends_on": {"macros": []}},
    "macro.dbt.ref": {"macro_sql": "flags.WHICH", "depends_on": {"macros": []}},
}


def _model(*macros):
    return {"raw_code": "select {{ outer() }}", "depends_on": {"macros": list(macros)}}


def test_branch_inside_a_called_macro_is_found():
    assert "flags.WHICH" in command_dependent_source(_model("macro.p.outer"), MACROS)


def test_dbt_own_macros_do_not_count():
    assert command_dependent_source(_model("macro.dbt.ref"), MACROS) == ""
