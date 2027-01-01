"""Edits that were once answered wrongly: three called "same" although rows can differ, and one shape of two that were
called "different" on rows the upstream model cannot produce."""
import pytest

pytest.importorskip("duckdb")
pytest.importorskip("sqlglot")

from test_dbtimpact import M, _manifest  # noqa: E402

from fixwitness import dbtimpact  # noqa: E402


def _table(**columns):
    return {"columns": {name: {"name": name, "data_type": kind} for name, kind in columns.items()}}


SOURCES = {"orders": _table(order_id="integer", customer_id="integer", amount="integer", status="varchar"),
           "customers": _table(customer_id="integer", name="varchar")}
ORDERS = 'from "main"."orders"'
JOINED = ('select o.order_id, c.name from "main"."orders" o {} join "main"."customers" c '
          "on o.customer_id = c.customer_id")

MISSED = {
    "a left join turned into an inner join": (JOINED.format("left"), JOINED.format("inner"), ["orders", "customers"]),
    "rank turned into dense_rank": (
        f"select order_id, rank() over (partition by customer_id order by amount) as r {ORDERS}",
        f"select order_id, dense_rank() over (partition by customer_id order by amount) as r {ORDERS}", ["orders"]),
    "a case dropped from a ratio": (
        f"select customer_id, sum(case when status = 'paid' then amount end) / sum(amount) as share {ORDERS} group by 1",
        f"select customer_id, sum(amount) / sum(amount) as share {ORDERS} group by 1", ["orders"]),
}


@pytest.mark.parametrize("name", sorted(MISSED))
def test_an_edit_that_can_change_rows_is_not_called_same(name):
    old, new, reads = MISSED[name]
    res = dbtimpact.dbt_impact(_manifest({"mart": M(old, reads)}, SOURCES), _manifest({"mart": M(new, reads)}, SOURCES))
    row = res["models"][0]
    assert row["status"] == "DIFFERS", row


def test_a_date_plus_an_integer_column_gets_an_answer():
    invoices = {"invoices": _table(id="integer", issued="date", terms="integer")}
    old = 'select id, issued + terms as due from "main"."invoices"'
    new = 'select id, issued - terms as due from "main"."invoices"'
    res = dbtimpact.dbt_impact(_manifest({"mart": M(old, ["invoices"])}, invoices),
                               _manifest({"mart": M(new, ["invoices"])}, invoices))
    assert res["models"][0]["status"] == "DIFFERS", res["models"][0]


def test_a_null_the_upstream_model_cannot_produce_is_not_a_difference():
    staged = f"select order_id, coalesce(status, 'none') as status {ORDERS}"
    old = 'select count(status) as n from "main"."stg"'
    new = 'select count(*) as n from "main"."stg"'
    manifests = [_manifest({"stg": M(staged, ["orders"]), "mart": M(sql, ["stg"])}, SOURCES) for sql in (old, new)]
    for local in (False, True):
        res = dbtimpact.dbt_impact(*manifests, local=local)
        row = next(r for r in res["models"] if r["model"] == "mart")
        assert row["status"] != "DIFFERS", row
