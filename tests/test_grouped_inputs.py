"""Changes that only show when several rows fall in one group, a row has no partner, or a count of days meets a date."""
import pytest

pytest.importorskip("duckdb")
pytest.importorskip("sqlglot")

from fixwitness import sqlequiv


def check(old, new, schema):
    return sqlequiv.check_equivalence(old, new, schema, "duckdb", "duckdb", literal_gate=True)


LANES = {"f": {"shipment_id": "integer", "status": "text", "lane": "text", **{f"x{i}": "text" for i in range(30)},
               "distance_miles": "number", "revenue": "number"}}
RATIO = ("select lane, round({num} / nullif(sum(distance_miles), 0), 2) as r from f "
         "where status = 'delivered' and lane <> '' group by lane")


def test_case_dropped_from_a_ratio_is_different():
    old = RATIO.format(num="sum(case when distance_miles is not null then revenue end)")
    assert check(old, RATIO.format(num="sum(revenue)"), LANES)["verdict"] == "different"


def test_rank_to_dense_rank_is_different():
    schema = {"f": {"shipment_id": "integer", "carrier_id": "integer", "on_time": "boolean", "status": "text"},
              "c": {"carrier_id": "integer", "mode": "text"}}
    sql = ("with r as (select c.mode, f.carrier_id, avg(case when f.on_time then 1.0 else 0.0 end) as rate "
           "from f join c on f.carrier_id = c.carrier_id where f.status = 'delivered' group by 1, 2) "
           "select carrier_id, {fn}() over (partition by mode order by rate desc) as k from r")
    assert check(sql.format(fn="rank"), sql.format(fn="dense_rank"), schema)["verdict"] == "different"


def test_left_to_inner_join_is_different():
    schema = {"s": {"shipment_id": "integer", "status": "text"}, "i": {"shipment_id": "integer", "amount": "number"}}
    sql = ("with r as (select shipment_id, sum(amount) as revenue from i group by 1), "
           "m as (select s.shipment_id from s left join r on s.shipment_id = r.shipment_id "
           "where s.status is distinct from 'cancelled' or r.revenue > 0) "
           "select s.shipment_id, m.shipment_id as matched from s {join} join m on s.shipment_id = m.shipment_id")
    assert check(sql.format(join="left"), sql.format(join="inner"), schema)["verdict"] == "different"


def test_days_added_to_a_date_runs():
    schema = {"t": {"invoice_date": "date", "payment_terms_days": "integer", "paid": "boolean"}}
    sql = "select invoice_date + payment_terms_days as due from t where {where}"
    rec = check(sql.format(where="paid"), sql.format(where="paid is not false"), schema)
    assert rec["verdict"] == "different"
    assert check(sql.format(where="paid"), sql.format(where="paid = true"), schema)["verdict"] == "equivalent"
