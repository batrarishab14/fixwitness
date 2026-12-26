"""A model that asks which dbt command is running renders one way under `dbt compile` and another under `dbt run`.
dbt-check must check what a run builds, and say nothing when it cannot render that."""
from __future__ import annotations

import subprocess

import pytest

pytest.importorskip("duckdb")
pytest.importorskip("sqlglot")

from fixwitness import dbtcheck, dbtmode  # noqa: E402

GUARD = "{% if flags.WHICH in ('run', 'build') %}, amount{% endif %}"


def _node(name, raw, parents=(), checksum="1", **extra):
    return {"resource_type": "model", "name": name, "raw_code": raw, "compiled_code": "select 1", "checksum": checksum,
            "depends_on": {"nodes": [f"model.p.{p}" for p in parents]}, "original_file_path": f"models/{name}.sql", **extra}


def _manifest(*nodes):
    return {"nodes": {f"model.p.{n['name']}": n for n in nodes}}


def _row(model, status):
    return {"model": model, "role": "edited", "status": status, "reason": "", "input_tables": {}}


def test_compile_sql_of_a_branching_model_gives_no_verdict():
    old = _manifest(_node("a", "select id"), _node("b", "select 1", ["a"]), _node("c", "select 1"))
    new = _manifest(_node("a", "select id" + GUARD, checksum="2"), _node("b", "select 1", ["a"]), _node("c", "select 1"))
    res = {"status": "DIFFERS", "models": [_row("a", "DIFFERS"), _row("b", "DIFFERS"), _row("c", "SAME")]}
    dbtcheck._refuse_compile_sql(res, old, new, "")
    assert [r["status"] for r in res["models"]] == ["UNVERIFIED", "UNVERIFIED", "SAME"]
    assert "flags.WHICH" in res["models"][0]["reason"] and "input_tables" not in res["models"][0]
    assert res["status"] == "UNVERIFIED"


def test_a_change_compile_cannot_show_is_listed():
    old = _manifest(_node("a", "select id" + GUARD))
    new = _manifest(_node("a", "select id" + GUARD + " -- other", checksum="2"))
    res = {"status": "SAME", "models": []}
    dbtcheck._refuse_compile_sql(res, old, new, "")
    assert [(r["model"], r["status"]) for r in res["models"]] == [("a", "UNVERIFIED")] and res["status"] == "UNVERIFIED"


def test_run_rendered_models_keep_their_verdict():
    done = {dbtmode.RUN_RENDERED_KEY: "run"}
    old = _manifest(_node("a", "select id"))
    new = _manifest(_node("a", "select id" + GUARD, checksum="2", **done))
    res = {"status": "SAME", "models": [_row("a", "SAME")]}
    dbtcheck._refuse_compile_sql(res, old, new, "")
    assert res["models"][0]["status"] == "SAME"


def test_dbt_check_reads_the_sql_dbt_run_builds(tmp_path):
    """End to end with real dbt: the guard is added around a column, so a run builds what it built before."""
    pytest.importorskip("dbt.adapters.duckdb")
    if not dbtcheck._dbt_python("dbt"):
        pytest.skip("dbt is not on PATH")
    (tmp_path / "models").mkdir()
    (tmp_path / "dbt_project.yml").write_text("name: p\nprofile: p\nversion: '1.0.0'\n")
    (tmp_path / "profiles.yml").write_text(
        "p:\n  target: dev\n  outputs:\n    dev: {type: duckdb, path: '" + str(tmp_path / "w.duckdb") + "'}\n")
    (tmp_path / ".gitignore").write_text("target/\nlogs/\n*.duckdb\n.fixwitness/\n")
    model = tmp_path / "models" / "a.sql"
    model.write_text("select 1 as id, 2 as amount\n")

    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=tmp_path, check=True,
                       capture_output=True)

    git("init", "-q")
    git("add", "-A")
    git("commit", "-qm", "base")
    model.write_text("select 1 as id\n{% if flags.WHICH in ('run', 'build') %}, 2 as amount{% endif %}\n")
    res = dbtcheck.check(tmp_path, real_types=False)
    assert [r["answer"] for r in res["models"]] in ([], ["same"]), res
    assert res["answer"] == "same"
    model.write_text("select 1 as id\n{% if flags.WHICH in ('run', 'build') %}, 3 as amount{% endif %}\n")
    res = dbtcheck.check(tmp_path, real_types=False)
    assert res["answer"] == "different", res
    assert "flags.WHICH" in res["models"][0]["unit_test_skipped"]


def test_one_side_incremental_and_the_other_not_gives_no_verdict():
    raw = "select * from t\n{% if is_incremental() %}\n  where created_on >= {{ lookback() }}\n{% endif %}"
    old = _manifest(dict(_node("a", raw), compiled_code="select * from t"))
    new = _manifest(dict(_node("a", raw, checksum="2"), compiled_code="select * from t\n  where created_on >= '2020'"))
    res = {"status": "DIFFERS", "models": [_row("a", "DIFFERS")]}
    dbtcheck._refuse_mixed_incremental(res, old, new)
    assert res["models"][0]["status"] == "UNVERIFIED" and res["status"] == "UNVERIFIED"
    res = {"status": "DIFFERS", "models": [_row("a", "DIFFERS")]}
    dbtcheck._refuse_mixed_incremental(res, new, new)
    assert res["models"][0]["status"] == "DIFFERS"
