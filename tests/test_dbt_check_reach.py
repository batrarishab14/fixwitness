"""dbt-check reach: a model with no answer once upstream models are inlined is checked on its own; `fixwitness dbt` is
short for dbt-check; the MCP check_edit tool sends a dbt model through the same check."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("duckdb")
pytest.importorskip("sqlglot")

sys.path.insert(0, str(Path(__file__).parent))
from test_dbtimpact import M, _manifest  # noqa: E402

from fixwitness import checkedits, dbtcheck, mcp_server  # noqa: E402


def _chain(last_filter: str):
    """events -> m00 -> m01 -> ... deeper than inlining goes; only the last model is edited."""
    n = checkedits.MAX_DEPTH + 3
    models = {"m00": M('select user_id, amount from "main"."events"', ["events"])}
    for i in range(1, n):
        models[f"m{i:02d}"] = M(f'select user_id, amount from "main"."m{i - 1:02d}"', [f"m{i - 1:02d}"])
    models["last"] = M(f'select user_id, amount from "main"."m{n - 1:02d}"{last_filter}', [f"m{n - 1:02d}"])
    return _manifest(models, {"events": {}})


def _write(tmp_path, old_filter, new_filter):
    (tmp_path / "old.json").write_text(json.dumps(_chain(old_filter)))
    (tmp_path / "new.json").write_text(json.dumps(_chain(new_filter)))
    return str(tmp_path / "old.json"), str(tmp_path / "new.json")


def test_too_deep_model_is_checked_on_its_own_and_says_so(tmp_path):
    old, new = _write(tmp_path, "", " where amount > 0")
    res = dbtcheck.check(tmp_path, base_manifest=old, manifest=new, unit_tests=tmp_path / "ut")
    row = {r["model"]: r for r in res["models"]}["last"]
    assert res["answer"] == "different" and row["answer"] == "different"
    assert row["checked"] == "direct" and row["reason"].startswith(dbtcheck.DIRECT_NOTE)
    assert "deeper than" in row["first_pass_reason"]
    assert Path(row["unit_test"]).is_file() and "ref('m" in Path(row["unit_test"]).read_text()


def test_no_direct_keeps_the_first_answer(tmp_path):
    old, new = _write(tmp_path, "", " where amount > 0")
    res = dbtcheck.check(tmp_path, base_manifest=old, manifest=new, unit_tests=None, direct=False)
    row = {r["model"]: r for r in res["models"]}["last"]
    assert res["answer"] == "unverified" and row["reason_code"] == "TOO_DEEP" and "checked" not in row


def test_direct_check_can_answer_same(tmp_path):
    old, new = _write(tmp_path, " where amount > 0", " where 0 < amount")
    res = dbtcheck.check(tmp_path, base_manifest=old, manifest=new, unit_tests=None)
    row = {r["model"]: r for r in res["models"]}["last"]
    assert res["answer"] == "same" and row["checked"] == "direct"


def test_answers_from_the_first_pass_are_not_replaced():
    res = {"status": "DIFFERS", "models": [
        {"model": "a", "role": "edited", "status": "DIFFERS", "reason": "first"},
        {"model": "b", "role": "edited", "status": "UNVERIFIED", "reason_code": "DIALECT", "reason": "dialect"},
        {"model": "c", "role": "downstream", "status": "UNVERIFIED", "reason_code": "TOO_DEEP", "reason": "deep"},
        {"model": "d", "role": "edited", "status": "UNVERIFIED", "reason_code": "UNSURE", "reason": "unsure"}]}
    direct = {"models": [{"model": m, "role": "edited", "status": "SAME", "reason": ""} for m in "abc"]
              + [{"model": "d", "role": "edited", "status": "UNVERIFIED", "reason": "still"}]}
    dbtcheck._merge_direct(res, direct)
    got = {r["model"]: (r["status"], r.get("checked")) for r in res["models"]}
    assert got == {"a": ("DIFFERS", None), "b": ("UNVERIFIED", None), "c": ("UNVERIFIED", None),
                   "d": ("UNVERIFIED", None)}
    assert res["status"] == "DIFFERS"


def test_postgres_project_without_a_server_is_told_how(tmp_path):
    for name, sql in (("old", 'select id / 2 as h from "main"."t"'), ("new", 'select id / 3 as h from "main"."t"')):
        (tmp_path / f"{name}.json").write_text(json.dumps(_manifest({"a": M(sql, ["t"])}, {"t": {}}, adapter="postgres")))
    res = dbtcheck.check(tmp_path, base_manifest=tmp_path / "old.json", manifest=tmp_path / "new.json", unit_tests=None)
    row = res["models"][0]
    assert row["answer"] == "unverified" and row["reason_code"] == "DIALECT" and "--postgres-url" in row["reason"]


def test_dbt_is_short_for_dbt_check(tmp_path):
    old, new = _write(tmp_path, "", " where amount > 0")
    p = subprocess.run([sys.executable, "-m", "fixwitness", "dbt", "--base-manifest", old, "--manifest", new,
                        "--unit-tests", ""], capture_output=True, text=True)
    assert p.returncode == 1, p.stderr
    assert p.stdout.startswith("fixwitness dbt-check: different")


def _project(tmp_path):
    (tmp_path / "models").mkdir()
    (tmp_path / "dbt_project.yml").write_text("name: t\nversion: '1.0.0'\nprofile: t\nmodel-paths: [models]\n")
    (tmp_path / "profiles.yml").write_text("t:\n  target: dev\n  outputs:\n    dev: {type: duckdb, path: dev.duckdb}\n")
    (tmp_path / "models" / "src.sql").write_text("select 1 as id, 5 as amount\n")
    (tmp_path / "models" / "big.sql").write_text("select id, amount from {{ ref('src') }}\n")
    return tmp_path / "models" / "big.sql"


def test_check_edit_routes_only_jinja_models_of_a_project(tmp_path, monkeypatch):
    model = _project(tmp_path)
    monkeypatch.setattr(mcp_server.shutil, "which", lambda name: "/usr/bin/dbt")
    assert mcp_server._dbt_project_of({"path": str(model)}) == tmp_path.resolve()
    assert mcp_server._dbt_project_of({"path": str(model), "schema": "s.sql"}) is None
    assert mcp_server._dbt_project_of({"path": str(tmp_path / "models" / "src.sql")}) is None   # plain SQL
    monkeypatch.setattr(mcp_server.shutil, "which", lambda name: None)
    assert mcp_server._dbt_project_of({"path": str(model)}) is None


@pytest.mark.skipif(not shutil.which("dbt") or not shutil.which("git"), reason="needs dbt (dbt-duckdb) and git")
def test_check_edit_on_a_dbt_model_runs_dbt_check(tmp_path, monkeypatch):
    model = _project(tmp_path)
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@example.com")
    for cmd in (["git", "init", "-q"], ["git", "add", "."], ["git", "commit", "-qm", "base"]):
        subprocess.run(cmd, cwd=tmp_path, check=True, env=env)
    model.write_text("select id, amount from {{ ref('src') }} where amount > 10\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DBT_SEND_ANONYMOUS_USAGE_STATS", "False")
    out = mcp_server._check_edit({"path": "models/big.sql"})
    assert out["structuredContent"]["answer"] == "different", out
    assert out["content"][0]["text"].startswith("fixwitness dbt-check: different")


@pytest.mark.skipif(not shutil.which("dbt"), reason="needs dbt (dbt-duckdb)")
def test_real_column_types_stop_a_false_alarm_from_an_inferred_type(tmp_path, monkeypatch):
    """price is an integer column: round(price, 0) changes nothing. Without the warehouse's types it was guessed to be
    a decimal, and dbt-check reported a difference that the real column can never show."""
    model = _project(tmp_path)
    (tmp_path / "seeds").mkdir()
    (tmp_path / "seeds" / "items.csv").write_text("id,price\n1,5\n2,7\n")
    with (tmp_path / "dbt_project.yml").open("a") as f:
        f.write("seed-paths: [seeds]\n")
    model.write_text("select id, price from {{ ref('items') }}\n")
    monkeypatch.setenv("DBT_SEND_ANONYMOUS_USAGE_STATS", "False")
    monkeypatch.setenv("DBT_PROFILES_DIR", str(tmp_path))
    subprocess.run(["dbt", "seed"], cwd=tmp_path, check=True, capture_output=True)
    env = dict(os.environ)
    base = dbtcheck.compile_project(tmp_path, tmp_path / "base_target", env=env)
    model.write_text("select id, round(price, 0) as price from {{ ref('items') }}\n")
    found = dbtcheck.column_types(tmp_path, tmp_path / "types", "dbt compile", env)
    assert found and "seed.t.items" in found.read_text()
    res = dbtcheck.check(tmp_path, base_manifest=base, unit_tests=None)
    assert res["answer"] == "same", res


def test_column_types_only_for_a_dbt_compile_command(tmp_path):
    assert dbtcheck.column_types(tmp_path, tmp_path, "make compile", dict(os.environ)) is None
