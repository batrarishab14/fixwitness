"""An edit the compiled SQL does not show (incremental logic, seed data) is never answered SAME."""
from __future__ import annotations

import copy
import sys
from pathlib import Path

import pytest

pytest.importorskip("duckdb")
pytest.importorskip("sqlglot")

sys.path.insert(0, str(Path(__file__).parent))
from test_dbtimpact import M, _manifest  # noqa: E402

from fixwitness import dbtimpact, notcompiled  # noqa: E402

SQL = 'select user_id, ts from "main"."events"'
INC = ("select user_id, ts from {{ source('src', 'events') }}\n"
       "{% if is_incremental() %}\nwhere ts > (select max(ts) from {{ this }})\n{% endif %}\n")
DOWN = 'select count(*) as n from "main"."inc"'


def project(raw=INC, config=None, macro_sql=None, compiled=SQL):
    m = _manifest({"inc": M(compiled, ["events"]), "down": M(DOWN, ["inc"]), "other": M(SQL, ["events"])},
                  {"events": {}})
    node = m["nodes"]["model.proj.inc"]
    node["raw_code"] = raw
    node["config"] = {"materialized": "incremental", "unique_key": "user_id", **(config or {})}
    if macro_sql is not None:
        node["depends_on"]["macros"] = ["macro.proj.since"]
        m["macros"] = {"macro.proj.since": {"package_name": "proj", "macro_sql": macro_sql}}
    return m


def answers(old, new):
    res = dbtimpact.dbt_impact(old, new)
    return res["status"], {r["model"]: r["status"] for r in res["models"]}, res


@pytest.mark.parametrize("new", [
    project(raw=INC.replace("ts >", "ts >=")),
    project(raw=INC.replace("(select max(ts) from {{ this }})", "'9999-01-01'")),
    project(config={"unique_key": "ts"}),
    project(config={"incremental_strategy": "append"}),
    project(config={"materialized": "table"}),
], ids=["boundary", "drops-new-rows", "unique-key", "strategy", "materialized"])
def test_incremental_edit_is_not_same(new):
    status, rows, _ = answers(project(), new)
    assert status == "UNVERIFIED"
    assert rows == {"inc": "UNVERIFIED", "down": "UNVERIFIED"}


def test_macro_behind_an_incremental_model():
    status, rows, _ = answers(project(macro_sql="{% macro since() %} ts > 1 {% endmacro %}"),
                              project(macro_sql="{% macro since() %} ts >= 1 {% endmacro %}"))
    assert status == "UNVERIFIED" and rows["inc"] == "UNVERIFIED"


def test_comment_and_layout_edits_stay_same():
    new = project(raw="-- note\n{# why #}\n" + INC.replace("select user_id, ts", "select   user_id,\n  ts"))
    status, rows, _ = answers(project(), new)
    assert status == "SAME" and rows == {}


def test_full_query_change_still_compared_and_a_difference_wins():
    new = project(raw=INC.replace("ts >", "ts >="), compiled=SQL + " where user_id > 0")
    status, rows, _ = answers(project(), new)
    assert status == "DIFFERS" and rows["inc"] == "DIFFERS"


def test_seed_edit_is_not_same():
    old = _manifest({"a": M('select id from "main"."s"', ["s"]), "b": M('select id from "main"."a"', ["a"]),
                     "c": M('select id from "main"."t"', ["t"])}, {"t": {}}, seeds={"s": {}})
    old["nodes"]["model.proj.a"]["depends_on"]["nodes"] = ["seed.proj.s"]
    old["nodes"]["seed.proj.s"]["checksum"] = {"name": "sha256", "checksum": "1"}
    new = copy.deepcopy(old)
    new["nodes"]["seed.proj.s"]["checksum"]["checksum"] = "2"
    status, rows, res = answers(old, new)
    assert status == "UNVERIFIED" and rows == {"a": "UNVERIFIED", "b": "UNVERIFIED"}
    assert any("seed" in s for s in res["not_checked"])
    assert answers(old, copy.deepcopy(old))[0] == "SAME"


def test_seed_read_through_a_source_is_not_same():
    old = _manifest({"a": M('select id from "main"."s"', ["s"])}, {"s": {}}, seeds={"s": {}})
    old["nodes"]["seed.proj.s"]["checksum"] = {"name": "sha256", "checksum": "1"}
    new = copy.deepcopy(old)
    new["nodes"]["seed.proj.s"]["checksum"]["checksum"] = "2"
    status, rows, _ = answers(old, new)
    assert status == "UNVERIFIED" and rows == {"a": "UNVERIFIED"}


def test_quoted_text_is_kept():
    assert notcompiled._norm("x = '--a  b'  -- c") == "x = '--a  b'"
    assert notcompiled._norm("x = 'a b'") != notcompiled._norm("x = 'a  b'")
