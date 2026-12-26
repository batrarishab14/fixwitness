"""fixwitness dbt-check: one command for a dbt pull request (same / different / unverified, PR comment, unit tests),
and dbt unit tests for models that read other models (the parent model's output on the counterexample rows)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")
pytest.importorskip("duckdb")
pytest.importorskip("sqlglot")

sys.path.insert(0, str(Path(__file__).parent))
from test_dbtimpact import EV, M, STG0, STG1, MART, _manifest  # noqa: E402

from fixwitness import dbtcheck, dbtimpact, dbtunit  # noqa: E402

STG = 'select user_id, amount from "main"."events"'
FCT0 = 'select user_id, sum(amount) as total from "main"."stg_events" group by user_id'
FCT1 = 'select user_id, sum(amount) as total from "main"."stg_events" where amount > 0 group by user_id'


def _write(tmp_path, m0, m1):
    (tmp_path / "old.json").write_text(json.dumps(m0))
    (tmp_path / "new.json").write_text(json.dumps(m1))
    return str(tmp_path / "old.json"), str(tmp_path / "new.json")


def _fw(*args, cwd=None):
    return subprocess.run([sys.executable, "-m", "fixwitness", *args], capture_output=True, text=True, cwd=cwd)


def test_three_answers_comment_and_exit_code(tmp_path):
    old, new = _write(tmp_path, _manifest({"stg_events": M(STG0, ["events"]), "fct": M(MART, ["stg_events"])}, EV),
                      _manifest({"stg_events": M(STG1, ["events"]), "fct": M(MART, ["stg_events"])}, EV))
    p = _fw("dbt-check", "--base-manifest", old, "--manifest", new, "--unit-tests", str(tmp_path / "ut"),
            "--comment", str(tmp_path / "c.md"))
    assert p.returncode == 1, p.stderr
    first = p.stdout.splitlines()[0]
    assert first == "fixwitness dbt-check: different (2 different, 0 unverified, 0 same)"
    assert "dbt unit test: " + str(tmp_path / "ut" / "fixwitness_stg_events.yml") in p.stdout
    c = (tmp_path / "c.md").read_text()
    assert c.startswith(dbtcheck.MARKER)
    assert "| Different | 2 |" in c and "**Different**" in c and "```yaml" in c and "unit_tests:" in c


def test_same_exits_zero_and_json_has_answers(tmp_path):
    m = _manifest({"a": M('select id from "main"."t"', ["t"])}, {"t": {}})
    m1 = _manifest({"a": M('select id from "main"."t" where 1 = 1', ["t"])}, {"t": {}})
    old, new = _write(tmp_path, m, m1)
    p = _fw("dbt-check", "--base-manifest", old, "--manifest", new, "--json")
    assert p.returncode == 0, p.stdout + p.stderr
    res = json.loads(p.stdout)
    assert res["answer"] == "same" and [r["answer"] for r in res["models"]] == ["same"]
    assert "record_path" not in res["models"][0]


def test_fail_on(tmp_path):
    old, new = _write(tmp_path, _manifest({"stg_events": M(STG0, ["events"])}, EV), _manifest({"stg_events": M(STG1, ["events"])}, EV))
    assert _fw("dbt-check", "--base-manifest", old, "--manifest", new, "--fail-on", "never").returncode == 0
    assert _fw("dbt-check", "--base-manifest", old, "--manifest", new, "--fail-on", "different").returncode == 1


def test_not_a_dbt_project_is_one_line(tmp_path):
    p = _fw("dbt-check", cwd=tmp_path)
    assert p.returncode == 2
    assert "dbt_project.yml" in p.stderr and "Traceback" not in p.stderr


def test_unverified_is_never_a_pass():
    res = {"status": "UNVERIFIED", "answer": "unverified",
           "models": [{"model": "a", "role": "edited", "status": "UNVERIFIED", "answer": "unverified", "reason": "needs schema"},
                      {"model": "b", "role": "edited", "status": "SAME", "answer": "same", "proved": True}]}
    c = dbtcheck.render_comment(res)
    assert "no difference found, but some models have no answer" in c
    assert "`a`: needs schema" in c and "proved: b" in c
    assert dbtcheck.render_comment(dict(res, models=res["models"] * 4000), limit=5000).endswith("artifact)")


def test_model_reading_an_unchanged_model_gets_a_test(tmp_path):
    typed = {"events": {"columns": {"user_id": {"name": "user_id", "data_type": "integer"},
                                    "amount": {"name": "amount", "data_type": "integer"}}}}
    m0 = _manifest({"stg_events": M(STG, ["events"]), "fct": M(FCT0, ["stg_events"])}, typed)
    m1 = _manifest({"stg_events": M(STG, ["events"]), "fct": M(FCT1, ["stg_events"])}, typed)
    old, new = _write(tmp_path, m0, m1)
    p = _fw("dbt-impact", "--base-manifest", old, "--manifest", new, "--unit-tests", str(tmp_path / "ut"), "--json")
    assert p.returncode == 1, p.stderr
    row = {r["model"]: r for r in json.loads(p.stdout)["models"]}["fct"]
    assert "record_path" not in row and "replay" not in row
    t = yaml.safe_load(Path(row["unit_test"]).read_text())["unit_tests"][0]
    assert [g["input"] for g in t["given"]] == ["ref('stg_events')"]
    assert t["given"][0]["rows"], "the parent's output on the counterexample rows"
    # the expected rows are fct's old output over those parent rows: replay it on DuckDB
    import duckdb
    con = duckdb.connect()
    rows = t["given"][0]["rows"]
    con.execute("create table stg_events (user_id integer, amount integer)")
    for r in rows:
        con.execute("insert into stg_events values (?, ?)", [r["user_id"], r["amount"]])
    got = sorted(tuple(None if v is None else str(v) for v in x) for x in con.execute(FCT0.replace('"main".', "")).fetchall())
    want = sorted(tuple(e[k] for k in ("user_id", "total")) for e in t["expect"]["rows"])
    assert got == want
    got_new = sorted(tuple(None if v is None else str(v) for v in x) for x in con.execute(FCT1.replace('"main".', "")).fetchall())
    assert got_new != want


def test_parent_also_changed_is_explained(tmp_path):
    m0 = _manifest({"stg_events": M(STG0, ["events"]), "fct": M(FCT0, ["stg_events"])}, EV)
    m1 = _manifest({"stg_events": M(STG1, ["events"]), "fct": M(FCT1, ["stg_events"])}, EV)
    res = dbtimpact.dbt_impact(m0, m1, out_dir=str(tmp_path / "rec"))
    out = {o["model"]: o for o in dbtunit.from_impact(res, m1, tmp_path / "ut", old_manifest=m0)}
    assert out["stg_events"]["status"] == "written"
    assert out["fct"]["status"] == "skipped" and "stg_events" in out["fct"]["reason"]


DBT = os.environ.get("FIXWITNESS_DBT") or shutil.which("dbt")


@pytest.mark.skipif(not DBT, reason="dbt not installed (set FIXWITNESS_DBT to a dbt with dbt-duckdb)")
def test_real_dbt_project_against_git_head(tmp_path):
    proj = tmp_path / "p"
    (proj / "models").mkdir(parents=True)
    (proj / "seeds").mkdir()
    (proj / "dbt_project.yml").write_text("name: p\nversion: '1.0'\nprofile: p\n")
    (proj / "profiles.yml").write_text("p:\n  target: dev\n  outputs:\n    dev: {type: duckdb, path: p.duckdb}\n")
    (proj / "seeds" / "orders.csv").write_text("id,cust,amount,status\n1,a,10,paid\n")
    (proj / "models" / "stg_orders.sql").write_text("select id, cust, amount, status from {{ ref('orders') }}")
    (proj / "models" / "fct.sql").write_text(
        "select cust, sum(amount) as total from {{ ref('stg_orders') }} where status = 'paid' group by cust")
    (proj / ".gitignore").write_text("target/\n*.duckdb\n.fixwitness/\nlogs/\n")
    for a in (["init", "-q"], ["add", "."], ["-c", "user.email=a@b", "-c", "user.name=t", "commit", "-qm", "base"]):
        subprocess.run(["git", "-C", str(proj), *a], check=True, capture_output=True)
    (proj / "models" / "fct.sql").write_text(
        "select cust, sum(amount) as total from {{ ref('stg_orders') }} where status <> 'void' group by cust")
    env = dict(os.environ, DO_NOT_TRACK="1", PATH=str(Path(DBT).parent) + os.pathsep + os.environ["PATH"])
    p = subprocess.run([sys.executable, "-m", "fixwitness", "dbt-check"], cwd=proj, env=env, capture_output=True, text=True)
    assert p.returncode == 1, p.stdout + p.stderr
    assert p.stdout.startswith("fixwitness dbt-check: different (1 different")
    ut = proj / ".fixwitness" / "unit_tests" / "fixwitness_fct.yml"
    t = yaml.safe_load(ut.read_text())["unit_tests"][0]
    assert t["given"][0]["input"] == "ref('stg_orders')"
    shutil.copy(ut, proj / "models" / "fixwitness_fct.yml")
    run = lambda *a: subprocess.run([DBT, *a], cwd=proj, env=env, capture_output=True, text=True)  # noqa: E731
    assert run("seed").returncode == 0 and run("run", "--empty").returncode == 0
    bad = run("test", "--select", "test_type:unit")
    assert bad.returncode != 0 and "FAIL" in bad.stdout
    subprocess.run(["git", "-C", str(proj), "checkout", "models/fct.sql"], check=True)
    assert run("run", "--empty").returncode == 0
    ok = run("test", "--select", "test_type:unit")
    assert ok.returncode == 0, ok.stdout[-2000:]
