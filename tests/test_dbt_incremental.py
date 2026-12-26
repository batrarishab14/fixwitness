"""dbt-check on a change inside is_incremental(): the incremental query of both versions is compared."""
from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from fixwitness import dbtmode, incremental

SRC = ("{{ config(materialized='incremental') }}\nselect id, day from {{ source('raw', 'events') }}\n"
       "{% if is_incremental() %}\nwhere day > (select coalesce(max(day), 0) from {{ this }})\n{% endif %}\n")


def _node(raw: str, code: str, **config) -> dict:
    return {"resource_type": "model", "name": "daily", "raw_code": raw, "compiled_code": code,
            "relation_name": '"db"."main"."daily"', "config": {"materialized": "incremental", **config},
            "depends_on": {"nodes": [], "macros": []}}


def _manifest(raw: str, code: str = "select 1", **config) -> dict:
    return {"nodes": {"model.p.daily": _node(raw, code, **config)}, "sources": {}, "macros": {}}


def test_targets_need_an_edit_and_the_same_settings():
    old = _manifest(SRC)
    assert incremental.targets(old, _manifest(SRC.replace("day >", "day >="))) == ["daily"]
    assert incremental.targets(old, _manifest(SRC)) == []
    assert incremental.targets(old, _manifest(SRC.replace("day >", "day >="), unique_key="id")) == []
    assert incremental.targets(old, _manifest(SRC.replace("day >", "day >="), materialized="table")) == []


def test_the_models_own_table_becomes_an_input():
    forced = _manifest(SRC, 'select id from "db"."raw"."events" where day > (select max(day) from "db"."main"."daily")')
    primary = _manifest(SRC, 'select id from "db"."raw"."events"')
    primary["nodes"]["model.p.daily"]["columns"] = {"day": {"name": "day", "data_type": "integer"}}
    out, done = incremental.splice(primary, forced, ["daily"])
    assert done == ["daily"]
    assert '"db"."main"."daily__existing"' in out["nodes"]["model.p.daily"]["compiled_code"]
    source = out["sources"]["source.fixwitness.existing.daily__existing"]
    assert source["columns"]["day"]["data_type"] == "integer"
    assert primary["nodes"]["model.p.daily"]["compiled_code"] == 'select id from "db"."raw"."events"'


@pytest.mark.parametrize("inc,identical,status", [
    ({"status": "DIFFERS", "reason": "0 rows vs 1 rows"}, [], "DIFFERS"),
    ({"status": "SAME"}, [], "UNVERIFIED"),
    ({"status": "UNVERIFIED", "reason": "no schema"}, [], "UNVERIFIED"),
    (None, ["daily"], "UNVERIFIED"),
])
def test_it_never_turns_an_answer_into_same(inc, identical, status):
    res = {"status": "UNVERIFIED", "models": [{"model": "daily", "status": "UNVERIFIED", "reason": "branch changed"}]}
    compared = {"models": [dict(inc, model="daily")]} if inc else {}
    incremental.add_incremental(res, compared, identical, ["daily"])
    assert res["models"][0]["status"] == status == res["status"]
    assert "incremental" in res["models"][0]["reason"]


def test_a_failed_second_compile_keeps_the_answer(tmp_path):
    for name, raw in (("old.json", SRC), ("new.json", SRC.replace("day >", "day >="))):
        (tmp_path / name).write_text(json.dumps(_manifest(raw)))
    res = {"status": "UNVERIFIED", "models": [{"model": "daily", "status": "UNVERIFIED",
                                               "reason": "the is_incremental() branch changed"}]}

    def boom(*_):
        raise RuntimeError("no table")

    (tmp_path / "project").mkdir()
    incremental.check_incremental(res, tmp_path / "project", tmp_path / "project", tmp_path / "old.json",
                                  tmp_path / "new.json", tmp_path, boom, boom)
    assert res["status"] == "UNVERIFIED"
    assert "could not be compared" in res["models"][0]["reason"]


@pytest.mark.skipif(not dbtmode.dbt_available("duckdb"), reason="needs dbt-core and dbt-duckdb")
@pytest.mark.parametrize("old,new,answer", [("where day >", "where day >=", "different"),
                                            ("where day > (", "where (day) > (", "unverified")])
def test_dbt_check_compares_the_incremental_query(tmp_path, old, new, answer):
    project = tmp_path / "p"
    (project / "models").mkdir(parents=True)
    (project / "dbt_project.yml").write_text("name: p\nversion: '1.0'\nprofile: p\n")
    (project / "profiles.yml").write_text(
        "p:\n  target: dev\n  outputs:\n    dev: {type: duckdb, path: dev.duckdb}\n")
    (project / "models" / "sources.yml").write_text(
        "version: 2\nsources:\n  - name: raw\n    schema: main\n    tables:\n      - name: events\n"
        "        columns:\n          - {name: id, data_type: integer}\n          - {name: day, data_type: integer}\n")
    (project / "models" / "daily.sql").write_text(SRC)
    (project / ".gitignore").write_text("target/\nlogs/\n.user.yml\n.fixwitness/\ndev.duckdb\n")
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com"]
    for cmd in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "base"]):
        subprocess.run([*git, *cmd], cwd=project, check=True)
    (project / "models" / "daily.sql").write_text(SRC.replace(old, new))
    env = dict(os.environ, DBT_SEND_ANONYMOUS_USAGE_STATS="false")
    p = subprocess.run([sys.executable, "-m", "fixwitness", "dbt-check", "--json"], cwd=project, env=env,
                       capture_output=True, text=True)
    res = json.loads(p.stdout)
    assert res["answer"] == answer, p.stdout
    assert "incremental" in res["models"][0]["reason"]
    assert not (project / "macros").exists()   # the override is written to a copy only
