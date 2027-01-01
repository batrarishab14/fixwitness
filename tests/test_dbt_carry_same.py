import json

import pytest

pytest.importorskip("sqlglot")

from fixwitness import dbtimpact

pytest.importorskip("duckdb")


def _manifest(**models):
    nodes = {f"model.p.{name}": {"resource_type": "model", "name": name, "compiled_code": sql,
                                 "relation_name": f'"db"."main"."{name}"', "config": {"materialized": "view"},
                                 "depends_on": {"nodes": [f"model.p.{r}" for r in reads]}}
             for name, (sql, reads) in models.items()}
    return {"metadata": {"adapter_type": "duckdb"}, "nodes": nodes, "sources": {}}


STG = "select id, qty from raw_orders"
MART = 'select id, qty / 2 as half from "db"."main"."stg"'


def _check(new_stg):
    old = _manifest(stg=(STG, []), mart=(MART, ["stg"]))
    new = _manifest(stg=(new_stg, []), mart=(MART, ["stg"]))
    res = dbtimpact.dbt_impact(json.loads(json.dumps(old)), new, schema_text="create table raw_orders(id int, qty int)")
    return {r["model"]: r for r in res["models"]}


def test_a_model_after_an_unchanged_result_is_not_run():
    rows = _check("select id, qty from raw_orders where 1 = 1")
    assert rows["stg"]["status"] == "SAME"
    assert rows["mart"]["status"] == "SAME" and rows["mart"]["carried"]


def test_a_changed_column_type_is_still_run_downstream():
    rows = _check("select id, cast(qty as double) as qty from raw_orders")
    assert not rows["mart"].get("carried")


def test_a_different_result_is_still_run_downstream():
    rows = _check("select id, qty + 1 as qty from raw_orders")
    assert rows["mart"]["status"] == "DIFFERS" and not rows["mart"].get("carried")


def test_models_without_an_answer_take_it_from_a_second_check():
    res = {"status": "UNVERIFIED", "models": [
        {"model": "a", "role": "edited", "status": "SAME", "same_columns": True},
        {"model": "b", "role": "downstream", "status": "UNVERIFIED", "reason_code": "TIMEOUT"},
        {"model": "c", "role": "downstream", "status": "UNVERIFIED", "reason_code": "COMMAND_DEPENDENT"}]}
    dbtimpact.carry_same(res)
    assert [r["status"] for r in res["models"]] == ["SAME", "SAME", "UNVERIFIED"]
