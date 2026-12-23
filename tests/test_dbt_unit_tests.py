"""Regression tests."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")          # test-only: the module itself must not need pyyaml
pytest.importorskip("duckdb")
pytest.importorskip("sqlglot")

dbtunit = pytest.importorskip("fixwitness.dbtunit", reason="dbt unit-test export (job UT) not built yet")

sys.path.insert(0, str(Path(__file__).parent))
from test_dbtimpact import EV, M, STG0, STG1, MART, _manifest  # noqa: E402

from fixwitness import dbtimpact  # noqa: E402

CE = {"label": "dup", "tables": {"events": "amount,user_id\n0.1,10\n0.1,10\n"},
      "old_result": "user_id,amount\n10,0.1\n", "new_result": "user_id,amount\n10,0.1\n10,0.1\n", "why": "1 rows vs 2 rows"}


def _one(text: str) -> dict:
    doc = yaml.safe_load(text)
    assert list(doc) == ["unit_tests"]
    assert len(doc["unit_tests"]) == 1
    return doc["unit_tests"][0]


# ---------- the fixwitness CSV ----------

def test_read_csv_keeps_null_apart_from_empty_string():
    cols, rows = dbtunit.read_csv('a,b,c\n1,,""\n"x,y",2,\n')
    assert cols == ["a", "b", "c"]
    assert rows == [{"a": "1", "b": None, "c": ""}, {"a": "x,y", "b": "2", "c": None}]


def test_read_csv_header_only_is_no_rows():
    assert dbtunit.read_csv("n,total\n") == (["n", "total"], [])


# ---------- one unit test from one counterexample ----------

def test_unit_test_from_counterexample_default_inputs():
    out = dbtunit.unit_test("stg_events", CE, why="1 rows vs 2 rows")
    assert out["status"] == "written"
    t = _one(out["yaml"])
    assert t["name"] == out["name"] and t["name"].startswith("fixwitness_stg_events_")
    assert t["model"] == "stg_events"
    assert "1 rows vs 2 rows" in t["description"]
    assert t["given"] == [{"input": "ref('events')", "rows": [{"amount": "0.1", "user_id": "10"},
                                                              {"amount": "0.1", "user_id": "10"}]}]
    assert t["expect"] == {"rows": [{"user_id": "10", "amount": "0.1"}]}


def test_values_are_quoted_strings_and_null_is_null():
    ce = {"tables": {"t": 'id,code,flag\n007,,""\n1,true,x\n'}, "old_result": "id,code\n007,\n", "why": "w"}
    out = dbtunit.unit_test("m", ce)
    assert out["status"] == "written"
    t = _one(out["yaml"])
    assert t["given"][0]["rows"] == [{"id": "007", "code": None, "flag": ""}, {"id": "1", "code": "true", "flag": "x"}]
    assert t["expect"]["rows"] == [{"id": "007", "code": None}]
    for v in ("'007'", '"007"'):
        if v in out["yaml"]:
            break
    else:
        pytest.fail("007 must be written as a quoted string so YAML does not read it as the integer 7")


def test_empty_old_result_expects_no_rows():
    ce = dict(CE, old_result="user_id,amount\n")
    t = _one(dbtunit.unit_test("stg_events", ce)["yaml"])
    assert t["expect"] == {"rows": []}


def test_old_model_error_is_skipped_with_a_reason():
    ce = dict(CE, old_result="error: Conversion Error: Could not convert string 'x' to INT32")
    out = dbtunit.unit_test("stg_events", ce)
    assert out["status"] == "skipped"
    assert "old" in out["reason"] and "yaml" not in out


def test_given_inputs_mapped_and_unused_parents_get_no_rows():
    inputs = {"events": "source('app', 'events')", "users": "ref('stg_users')"}
    t = _one(dbtunit.unit_test("stg_events", CE, inputs=inputs)["yaml"])
    by = {g["input"]: g["rows"] for g in t["given"]}
    assert set(by) == {"source('app', 'events')", "ref('stg_users')"}
    assert len(by["source('app', 'events')"]) == 2
    assert by["ref('stg_users')"] == []


def test_table_that_is_not_a_direct_parent_is_skipped_and_named():
    out = dbtunit.unit_test("fct", CE, inputs={"stg_events": "ref('stg_events')"})
    assert out["status"] == "skipped"
    assert "events" in out["reason"]


def test_same_input_same_yaml():
    a = dbtunit.unit_test("stg_events", CE)
    b = dbtunit.unit_test("stg_events", CE)
    assert a == b
    c = dbtunit.unit_test("stg_events", dict(CE, tables={"events": "amount,user_id\n0.2,10\n0.2,10\n"}))
    assert c["name"] != a["name"]


def test_odd_column_names_round_trip():
    ce = {"tables": {"t": 'id,"Order Total",select\n1,2,3\n'}, "old_result": 'id,"Order Total"\n1,2\n', "why": "w"}
    t = _one(dbtunit.unit_test("m", ce)["yaml"])
    assert t["given"][0]["rows"] == [{"id": "1", "Order Total": "2", "select": "3"}]
    assert t["expect"]["rows"] == [{"id": "1", "Order Total": "2"}]


# ---------- the dbt inputs of a model, from the manifest ----------

def _rich_manifest():
    m = _manifest({"stg_events": M(STG1, ["events"]), "fct": M(MART, ["stg_events"])}, EV,
                  seeds={"country_codes": {}})
    m["sources"]["source.proj.src.events"].update(source_name="app", identifier="raw_events",
                                                   relation_name='"main"."raw_events"')
    m["nodes"]["model.proj.fct"]["depends_on"]["nodes"].append("seed.proj.country_codes")
    return m


def test_dbt_inputs_from_manifest():
    m = _rich_manifest()
    assert dbtunit.dbt_inputs(m, "stg_events") == {"raw_events": "source('app', 'events')"}
    assert dbtunit.dbt_inputs(m, "fct") == {"stg_events": "ref('stg_events')", "country_codes": "ref('country_codes')"}
    assert dbtunit.dbt_inputs(m, "no_such_model") == {}


# ---------- from a dbt-impact result ----------

def _impact():
    m0 = _manifest({"stg_events": M(STG0, ["events"]), "fct": M(MART, ["stg_events"])}, EV)
    m1 = _manifest({"stg_events": M(STG1, ["events"]), "fct": M(MART, ["stg_events"])}, EV)
    return m1, dbtimpact.dbt_impact(m0, m1)


def test_from_impact_writes_edited_model_and_explains_downstream(tmp_path):
    m1, res = _impact()
    out = dbtunit.from_impact(res, m1, tmp_path)
    by = {o["model"]: o for o in out}
    assert by["stg_events"]["status"] == "written"
    p = Path(by["stg_events"]["path"])
    assert p.parent == tmp_path and p.name == "fixwitness_stg_events.yml"
    t = _one(p.read_text(encoding="utf-8"))
    assert t["given"][0]["input"] == "source('src', 'events')"
    assert by["fct"]["status"] == "skipped" and "stg_events" in by["fct"]["reason"]
    rows = {r["model"]: r for r in res["models"]}
    assert rows["stg_events"]["unit_test"] == str(p)
    assert "unit_test_skipped" in rows["fct"]


def test_from_impact_ignores_same_and_unverified(tmp_path):
    m = _manifest({"a": M('select id from "main"."t"', ["t"])}, {"t": {}})
    res = dbtimpact.dbt_impact(m, m)
    assert dbtunit.from_impact(res, m, tmp_path) == []
    assert list(tmp_path.iterdir()) == []


def test_dbt_impact_cli_unit_tests_flag(tmp_path):
    m0 = _manifest({"stg_events": M(STG0, ["events"]), "fct": M(MART, ["stg_events"])}, EV)
    m1 = _manifest({"stg_events": M(STG1, ["events"]), "fct": M(MART, ["stg_events"])}, EV)
    (tmp_path / "old.json").write_text(json.dumps(m0))
    (tmp_path / "new.json").write_text(json.dumps(m1))
    ut = tmp_path / "ut"
    p = subprocess.run([sys.executable, "-m", "fixwitness", "dbt-impact", "--base-manifest", str(tmp_path / "old.json"),
                        "--manifest", str(tmp_path / "new.json"), "--unit-tests", str(ut), "--json"],
                       capture_output=True, text=True)
    assert p.returncode == 1, p.stderr
    res = json.loads(p.stdout)
    row = {r["model"]: r for r in res["models"]}["stg_events"]
    assert Path(row["unit_test"]).is_file() and Path(row["unit_test"]).parent == ut
    text = subprocess.run([sys.executable, "-m", "fixwitness", "dbt-impact", "--base-manifest", str(tmp_path / "old.json"),
                           "--manifest", str(tmp_path / "new.json"), "--unit-tests", str(ut)],
                          capture_output=True, text=True).stdout
    assert "dbt unit test: " + str(ut / "fixwitness_stg_events.yml") in text


def test_dbt_impact_without_flag_is_unchanged(tmp_path):
    m1, res = _impact()
    for r in res["models"]:
        assert "unit_test" not in r and "unit_test_skipped" not in r


def test_sql_equiv_cli_unit_test_flag(tmp_path):
    (tmp_path / "old.sql").write_text("select distinct user_id, amount from events")
    (tmp_path / "stg_events.sql").write_text("select user_id, amount from events")
    (tmp_path / "schema.sql").write_text("create table events (user_id integer, amount integer);")
    out = tmp_path / "ut.yml"
    p = subprocess.run([sys.executable, "-m", "fixwitness", "sql-equiv", str(tmp_path / "old.sql"),
                        str(tmp_path / "stg_events.sql"), "--schema", str(tmp_path / "schema.sql"), "--unit-test", str(out)],
                       capture_output=True, text=True)
    assert p.returncode == 1, p.stdout + p.stderr
    t = _one(out.read_text(encoding="utf-8"))
    assert t["model"] == "stg_events"                       # default: the stem of NEW
    assert t["given"][0]["input"] == "ref('events')"
    assert "dbt unit test: " + str(out) in p.stdout
    p2 = subprocess.run([sys.executable, "-m", "fixwitness", "sql-equiv", str(tmp_path / "old.sql"),
                         str(tmp_path / "stg_events.sql"), "--schema", str(tmp_path / "schema.sql"),
                         "--unit-test", str(tmp_path / "ut2.yml"), "--model", "my_model"], capture_output=True, text=True)
    assert _one((tmp_path / "ut2.yml").read_text(encoding="utf-8"))["model"] == "my_model"
    assert p2.returncode == 1


def test_sql_equiv_cli_same_writes_nothing(tmp_path):
    (tmp_path / "old.sql").write_text("select id from t where v > 0")
    (tmp_path / "new.sql").write_text("select id from t where v >= 1")
    (tmp_path / "schema.sql").write_text("create table t (id integer, v integer);")
    out = tmp_path / "ut.yml"
    p = subprocess.run([sys.executable, "-m", "fixwitness", "sql-equiv", str(tmp_path / "old.sql"), str(tmp_path / "new.sql"),
                        "--schema", str(tmp_path / "schema.sql"), "--unit-test", str(out)], capture_output=True, text=True)
    assert p.returncode == 0, p.stdout + p.stderr
    assert not out.exists()


# ---------- the real proof: dbt itself passes the test on the old model and fails it on the edit ----------

DBT = os.environ.get("FIXWITNESS_DBT") or shutil.which("dbt")


@pytest.mark.skipif(not DBT, reason="dbt not installed (set FIXWITNESS_DBT to a dbt with dbt-duckdb)")
def test_real_dbt_passes_on_old_fails_on_new(tmp_path):
    from fixwitness.sqlequiv import check_equivalence
    old = "select cust, sum(amount) as total from {src} where status = 'paid' group by cust"
    new = "select cust, sum(amount) as total from {src} where status <> 'void' group by cust"
    schema = {"orders": {"id": "integer", "cust": "text", "amount": "integer", "status": "text"}}
    rec = check_equivalence(old.format(src="orders"), new.format(src="orders"), schema, max_inputs=200)
    assert rec["verdict"] == "different"
    out = dbtunit.unit_test("fct", rec["counterexample"], inputs={"orders": "source('shop', 'orders')"},
                            why=rec["detail"])
    assert out["status"] == "written"

    proj = tmp_path / "p"
    (proj / "models").mkdir(parents=True)
    (proj / "seeds").mkdir()
    (proj / "dbt_project.yml").write_text("name: p\nversion: '1.0'\nprofile: p\n")
    (proj / "profiles.yml").write_text(f"p:\n  target: dev\n  outputs:\n    dev: {{type: duckdb, path: '{proj / 'p.duckdb'}'}}\n")
    (proj / "seeds" / "orders.csv").write_text("id,cust,amount,status\n1,a,10,paid\n")
    (proj / "models" / "sources.yml").write_text(
        "version: 2\nsources:\n  - name: shop\n    schema: main\n    tables:\n      - name: orders\n")
    (proj / "models" / "unit_tests.yml").write_text(out["yaml"])
    env = dict(os.environ, DBT_PROFILES_DIR=str(proj), DO_NOT_TRACK="1")

    def dbt_test(model_sql):
        (proj / "models" / "fct.sql").write_text(model_sql.format(src="{{ source('shop', 'orders') }}"))
        for cmd in (["seed"], ["run", "--empty"]):
            r = subprocess.run([DBT, *cmd, "--project-dir", str(proj)], capture_output=True, text=True, env=env, cwd=proj)
            assert r.returncode == 0, r.stdout[-2000:]
        return subprocess.run([DBT, "test", "--select", "test_type:unit", "--project-dir", str(proj)],
                              capture_output=True, text=True, env=env, cwd=proj)

    ok = dbt_test(old)
    assert ok.returncode == 0, ok.stdout[-3000:]
    bad = dbt_test(new)
    assert bad.returncode != 0 and "FAIL" in bad.stdout, bad.stdout[-3000:]
