"""Regression tests."""
import pytest

pytest.importorskip("duckdb")

from fixwitness import sqlequiv

def wide(table: dict, prefix: str, n: int = 14) -> dict:
    """Real staging tables are wide, which is what pushed the inputs that matter past the input limit."""
    return {**table, **{f"{prefix}{i}": "text" for i in range(n)}}


SCHEMA = {
    "a_accounts": wide({"account_id": "integer", "source": "text", "is_latest": "boolean"}, "a"),
    "campaigns": wide({"campaign_id": "integer", "account_id": "integer", "source": "text", "is_latest": "boolean"}, "c"),
    "stats": {"campaign_id": "integer", "source": "text", "date_day": "date", "spend": "number", "clicks": "integer"},
}
WINDOW = """with recent as (select campaign_id, source, sum(spend) as spend from stats
                            where date_day >= {edge} group by 1, 2)
select campaigns.campaign_id, coalesce(recent.spend, 0) as spend
from campaigns
join a_accounts on campaigns.account_id = a_accounts.account_id and campaigns.source = a_accounts.source
left join recent on campaigns.campaign_id = recent.campaign_id and campaigns.source = recent.source
where campaigns.is_latest and a_accounts.is_latest"""


def check(old, new, schema):
    return sqlequiv.check_equivalence(old, new, schema, "duckdb", "duckdb", 200, 1337, False, None, True, None,
                                      literal_gate=True)


def test_window_edge_relative_to_today_is_reached():
    old = WINDOW.format(edge="current_timestamp::timestamp - interval '45 days'")
    new = WINDOW.format(edge="cast(current_timestamp::timestamp - interval '45 days' as date)")
    assert check(old, new, SCHEMA)["verdict"] == "different"


def test_added_partition_column_is_reached():
    cols = ["id", "metric", "table_name", "column_name", "dimension", "dimension_value"]
    sql = ("with m as (select * from metrics), agg as (select {cols}, value, starts, ends, avg(value) over ("
           "partition by {by} order by starts rows between unbounded preceding and current row) as trend from m) "
           "select * from agg where value is not null and trend is not null "
           "and ends >= date_trunc('day', current_timestamp::timestamp) - interval '7 days'")
    schema = {"metrics": wide({"id": "text", "metric": "text", "table_name": "text", "column_name": "text",
                               "dimension": "text", "dimension_value": "text", "value": "number", "starts": "timestamp",
                               "ends": "timestamp"}, "m", 6)}
    old = sql.format(cols=", ".join(cols), by="metric, table_name, column_name")
    new = sql.format(cols=", ".join(cols), by="metric, table_name, column_name, dimension, dimension_value")
    assert check(old, new, schema)["verdict"] == "different"


def test_no_rows_on_any_input_is_not_equivalent():
    schema = {"t": {"id": "integer", "day": "date"}}
    rec = check("select id from t where day > date '2024-01-01' and day < date '2023-01-01'",
                "select id + 0 as id from t where day > date '2024-01-01' and day < date '2023-01-01'", schema)
    assert rec["verdict"] != "equivalent"


def test_partition_change_that_cannot_show_is_not_equivalent():
    schema = {"t": {"k": "integer", "kind": "text", "v": "number"}}
    sql = "select k, sum(v) over (partition by {by}) as s from t where kind = 'a'"
    rec = check(sql.format(by="k"), sql.format(by="k, kind"), schema)
    assert rec["verdict"] == "unverified" and "PARTITION BY" in rec["detail"]


def test_same_window_refactor_still_equivalent():
    old = WINDOW.format(edge="current_date - interval '45 days'")
    new = old.replace("coalesce(recent.spend, 0)", "coalesce(recent.spend, 0.0)")
    assert check(old, new, SCHEMA)["verdict"] == "equivalent"
