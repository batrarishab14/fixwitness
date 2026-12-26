"""A model whose macro did not find its table on one side compiles to `select ... limit 0`: no verdict, never
"different" (and never "same")."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

pytest.importorskip("duckdb")
pytest.importorskip("sqlglot")

sys.path.insert(0, str(Path(__file__).parent))
from test_dbtimpact import M, _manifest  # noqa: E402

from fixwitness import dbtimpact  # noqa: E402

FOUND = 'select * from "main"."account"'
MISSING = "select\n    cast(null as TEXT) as _dbt_source_relation\nlimit 0"
SRC = {"account": {"id": {"data_type": "int"}}}
STG = 'select _dbt_source_relation, id from "main"."stg_tmp"'
STG_NEW = 'select id from "main"."stg_tmp"'
MART = 'select count(*) as n from "main"."stg"'


def _models(tmp: str, stg: str) -> dict:
    return _manifest({"stg_tmp": M(tmp, ["account"]), "stg": M(stg, ["stg_tmp"]), "mart": M(MART, ["stg"])}, SRC)


@pytest.mark.parametrize("old,new", [(MISSING, FOUND), (FOUND, MISSING)])
def test_table_seen_on_one_side_only_is_unverified(old, new):
    res = dbtimpact.dbt_impact(_models(old, STG_NEW), _models(new, STG_NEW))
    rows = {r["model"]: r for r in res["models"]}
    assert res["status"] == "UNVERIFIED"
    assert rows["stg_tmp"]["reason_code"] == "MISSING_RELATION"
    assert rows["stg"]["reason_code"] == rows["mart"]["reason_code"] == "UPSTREAM_MISSING_RELATION"
    assert {r["status"] for r in rows.values()} == {"UNVERIFIED"}


def test_local_check_marks_only_the_model_itself():
    res = dbtimpact.dbt_impact(_models(MISSING, STG), _models(FOUND, STG), local=True)
    assert [(r["model"], r["reason_code"]) for r in res["models"]] == [("stg_tmp", "MISSING_RELATION")]


def test_edited_reader_is_still_checked_on_its_own():
    old, new = _models(MISSING, "select id from \"main\".\"stg_tmp\""), _models(
        FOUND, "select id from \"main\".\"stg_tmp\" where id > 0")
    res = dbtimpact.dbt_impact(old, new, local=True)
    assert {r["model"]: r["status"] for r in res["models"]}["stg"] == "DIFFERS"


@pytest.mark.parametrize("sql", ["select 1 as a limit 0", "select cast(null as int) as a limit 0"])
def test_placeholder_is_recognised(sql):
    assert dbtimpact._empty_placeholders(sql, "duckdb") == 1


@pytest.mark.parametrize("sql", ['select * from "t" limit 0', "select 1 as a limit 10", "select 'limit 0' as a"])
def test_ordinary_sql_is_not_a_placeholder(sql):
    assert dbtimpact._empty_placeholders(sql, "duckdb") == 0
