import json

import pytest
pytest.importorskip("sqlglot")

from fixwitness import dbtcheck

MACROS = {"macro.p.tmp": {"macro_sql": "{% if flags.WHICH == 'run' %}a{% endif %}", "depends_on": {"macros": []}}}


def _node(name, sql, reads=()):
    return {"resource_type": "model", "name": name, "compiled_code": sql,
            "depends_on": {"nodes": [f"model.p.{r}" for r in reads]}}


def _manifest(path, *nodes):
    path.write_text(json.dumps({"nodes": {f"model.p.{n['name']}": n for n in nodes}}), encoding="utf-8")
    return path


def test_a_macro_that_branches_on_the_command_marks_its_model():
    node = {"raw_code": "{{ tmp() }}", "depends_on": {"macros": ["macro.p.tmp"]}}
    assert dbtcheck._branches_on_command(node, MACROS)
    assert not dbtcheck._branches_on_command({"raw_code": "select 1"}, MACROS)


def test_the_last_changed_model_of_each_chain_is_not_built(tmp_path, monkeypatch):
    old = _manifest(tmp_path / "old.json", _node("raw", "1"), _node("tmp", "1", ["raw"]), _node("mart", "1", ["tmp"]))
    new = _manifest(tmp_path / "new.json", _node("raw", "1"), _node("tmp", "2", ["raw"]), _node("mart", "2", ["tmp"]))
    ran = []
    monkeypatch.setattr(dbtcheck, "_run", lambda cmd, *a: ran.append(cmd))
    assert dbtcheck.build_parents(tmp_path, old, new, "dbt compile", {}, tmp_path / "t") == ["mart", "tmp"]
    assert ran[0][:7] == ["dbt", "run", "--select", "+mart", "+tmp", "--exclude", "mart"]


def test_build_upstream_needs_a_dbt_compile_command(tmp_path):
    with pytest.raises(dbtcheck.CheckError):
        dbtcheck.build_parents(tmp_path, tmp_path, tmp_path, "make manifest", {}, tmp_path)


def test_a_parent_compiled_to_nulls_is_pointed_out(tmp_path):
    nulls = "select cast(null as text) a, cast(null as int) b, cast( null as date) c"
    manifest = _manifest(tmp_path / "m.json", _node("stg", nulls), _node("mart", "select 1", ["stg"]))
    res = {"models": [{"model": "mart", "status": "UNVERIFIED", "reason": "no rows."},
                      {"model": "stg", "status": "UNVERIFIED", "reason": "no rows"}]}
    dbtcheck._hint_build_upstream(res, manifest)
    assert "--build-upstream" in res["models"][0]["reason"]
    assert res["models"][1]["reason"] == "no rows"
