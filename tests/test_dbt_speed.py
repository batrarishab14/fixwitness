import os
import signal

import pytest

pytest.importorskip("sqlglot")

from fixwitness import coverage, dbtimpact, dbtworker

pytest.importorskip("duckdb")

from fixwitness.equiv import sql_adapter  # noqa: E402

SCHEMA = {"t": {"a": "integer", "b": "text"}}


def _run(sql, rows, schema=SCHEMA):
    return sql_adapter.execute(sql, None, schema, {"t": rows}).rows


def test_tables_are_reused_only_for_the_same_rows():
    assert _run("select a from t", [(1, "x")]) == [(1,)]
    assert _run("select b from t", [(1, "x")]) == [("x",)]
    assert _run("select a from t", [(2, "")]) == [(2,)]
    assert _run("select b from t", [(2, "")]) == [("",)]
    assert _run("select count(*) from t", []) == [(0,)]


def test_true_and_one_are_different_rows():
    schema = {"t": {"a": "text"}}
    assert _run("select a from t", [(1,)], schema) == [("1",)]
    assert _run("select a from t", [(True,)], schema) == [("true",)]


def test_a_statement_that_writes_does_not_keep_its_tables():
    try:
        _run("with x as (select 3 as a, 'z' as b) insert into t select * from x", [(1, "x")])
    except Exception:
        pass
    assert _run("select a from t", [(1, "x")]) == [(1,)]


def test_an_error_is_not_carried_to_the_next_query():
    with pytest.raises(Exception):
        _run("select nope from t", [(1, "x")])
    assert _run("select a from t", [(1, "x")]) == [(1,)]


def _manifest(where):
    stg = {"resource_type": "model", "name": "stg", "compiled_code": f"select id, qty from raw_orders where {where}",
           "relation_name": '"db"."main"."stg"', "config": {"materialized": "view"}, "depends_on": {"nodes": []}}
    nodes = {"model.p.stg": stg}
    for name, sql in (("big", 'select id from "db"."main"."stg" where qty > 5'),
                      ("total", 'select count(*) as n, sum(qty) as q from "db"."main"."stg"')):
        nodes[f"model.p.{name}"] = {"resource_type": "model", "name": name, "compiled_code": sql,
                                    "relation_name": f'"db"."main"."{name}"', "config": {"materialized": "view"},
                                    "depends_on": {"nodes": ["model.p.stg"]}}
    return {"metadata": {"adapter_type": "duckdb"}, "nodes": nodes, "sources": {}}


def _check(tmp_path):
    res = dbtimpact.dbt_impact(_manifest("qty > 0"), _manifest("qty >= 0"), out_dir=str(tmp_path),
                               schema_text="create table raw_orders(id int, qty int)")
    records = {p.name: p.read_text().replace(str(tmp_path), "") for p in sorted(tmp_path.glob("*.json"))}
    for row in res["models"]:
        row.pop("record_path", None), row.pop("replay", None)
    return res, records


def test_workers_give_the_answers_of_one_process(tmp_path, monkeypatch):
    monkeypatch.setenv(dbtworker.WORKERS_ENV, "1")
    one = _check(tmp_path / "one")
    monkeypatch.setenv(dbtworker.WORKERS_ENV, "2")
    (tmp_path / "json.py").write_text("raise SystemExit(3)")
    monkeypatch.chdir(tmp_path)
    ran = []
    popen = dbtworker.subprocess.Popen

    class Spy(popen):
        def communicate(self, *a, **k):
            out = super().communicate(*a, **k)
            ran.append(self.returncode)
            return out

    monkeypatch.setattr(dbtworker.subprocess, "Popen", Spy)
    assert _check(tmp_path / "two") == one
    assert ran and set(ran) == {0}
    assert any(r["status"] == "DIFFERS" for r in one[0]["models"])


def test_a_worker_that_dies_is_checked_again_here(tmp_path, monkeypatch):
    monkeypatch.setenv(dbtworker.WORKERS_ENV, "1")
    one = _check(tmp_path / "one")
    monkeypatch.setenv(dbtworker.WORKERS_ENV, "2")
    monkeypatch.setattr(dbtworker, "_START", "raise SystemExit(9)")
    assert _check(tmp_path / "two") == one


def test_coverage_stops_early_with_the_same_answer():
    class Case:
        def __init__(self, a):
            self.tables = {"t": [{"a": a, "b": "x"}]}

    gap = coverage.coverage_gaps("select a from t where a > 1", "select a from t where a > 2", SCHEMA, None, None,
                                 [Case(0), Case(5), Case(0)])
    assert gap["gaps"] == []
    gap = coverage.coverage_gaps("select a from t where a > 1", "select a from t where a > 2", SCHEMA, None, None,
                                 [Case(5), Case(6)])
    assert [g["rows"] for g in gap["gaps"]] == [2, 2]
