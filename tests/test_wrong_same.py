import calendar
import datetime
import json
import sys
import unittest
from pathlib import Path

from fixwitness import semantics, sqlequiv, witness

try:
    import duckdb  # noqa: F401
    import sqlglot
except ImportError:
    raise unittest.SkipTest("needs sqlglot and duckdb")

W09_SCHEMA = {
    "shipments": {
        "shipment_id": "integer",
        "warehouse_id": "integer",
        "delivered_date": "date",
        "promised_date": "date",
    }
}
W09_OLD = (
    "select warehouse_id, "
    "round(100.0 * sum(case when delivered_date <= promised_date then 1 else 0 end) / count(shipment_id), 2) "
    "as on_time_pct "
    "from shipments "
    "group by warehouse_id"
)
W09_NEW = (
    "select warehouse_id, "
    "round(100.0 * (sum(case when delivered_date <= promised_date then 1 else 0 end) / count(shipment_id)), 2) "
    "as on_time_pct "
    "from shipments "
    "group by warehouse_id"
)

W11_SCHEMA = {
    "invoices": {
        "invoice_id": "integer",
        "account_id": "integer",
        "billing_month": "date",
        "issued_at": "timestamp",
        "amount": "number",
        "status": "text",
    }
}
W11_OLD = (
    "select account_id, sum(amount) as total_amount "
    "from invoices "
    "where status = 'posted' "
    "and issued_at >= cast(date_trunc('month', billing_month) as timestamp) "
    "and issued_at < cast(date_trunc('month', billing_month) + interval 1 month as timestamp) "
    "group by account_id"
)
W11_NEW = (
    "select account_id, sum(amount) as total_amount "
    "from invoices "
    "where status = 'posted' "
    "and issued_at >= cast(date_trunc('month', billing_month) as timestamp) "
    "and issued_at <= cast(last_day(billing_month) as timestamp) "
    "group by account_id"
)

W14_SCHEMA = {
    "supplier_invoices": {
        "invoice_id": "integer",
        "vendor_code": "text",
        "invoice_date_raw": "text",
        "amount": "number",
        "currency": "text",
    }
}
W14_OLD = (
    "select date_trunc('month', to_date(invoice_date_raw, 'MM/DD/YYYY')) as invoice_month, "
    "sum(amount) as total_amount "
    "from supplier_invoices "
    "group by 1"
)
W14_NEW = (
    "select date_trunc('month', to_date(invoice_date_raw, 'DD/MM/YYYY')) as invoice_month, "
    "sum(amount) as total_amount "
    "from supplier_invoices "
    "group by 1"
)

W20_SCHEMA = {
    "subscriptions": {
        "subscription_id": "integer",
        "account_id": "integer",
        "plan_code": "text",
        "started_date": "date",
        "status": "text",
    },
    "cancellations": {
        "cancellation_id": "integer",
        "subscription_id": "integer",
        "cancelled_date": "date",
        "reason": "text",
    },
}
W20_OLD = (
    "with cancelled_subs as ("
    "select subscription_id from cancellations where reason = 'customer_request'"
    ") "
    "select s.subscription_id, s.account_id from subscriptions s "
    "where s.status = 'active' "
    "and s.subscription_id not in (select subscription_id from cancelled_subs)"
)
W20_NEW = (
    "with cancelled_subs as ("
    "select distinct subscription_id from cancellations where reason = 'customer_request'"
    ") "
    "select s.subscription_id, s.account_id from subscriptions s "
    "left join cancelled_subs c on s.subscription_id = c.subscription_id "
    "where s.status = 'active' and c.subscription_id is null"
)


class WrongSameTests(unittest.TestCase):
    def test_w09_postgres_different_and_duckdb_equivalent(self):
        r_pg = sqlequiv.check_equivalence(W09_OLD, W09_NEW, W09_SCHEMA, "postgres", "postgres", max_inputs=200)
        self.assertEqual(r_pg["verdict"], "different")
        r_duck = sqlequiv.check_equivalence(W09_OLD, W09_NEW, W09_SCHEMA, "duckdb", "duckdb", max_inputs=200)
        self.assertEqual(r_duck["verdict"], "equivalent")

    def test_semantics_kind_units(self):
        kinds = semantics._kinds({"t": {"x": "integer", "y": "number"}})
        self.assertEqual(semantics._kind(sqlglot.parse_one("sum(x)"), kinds), "integer")
        self.assertEqual(semantics._kind(sqlglot.parse_one("case when x > 0 then 1 else 0 end"), kinds), "integer")
        self.assertEqual(semantics._kind(sqlglot.parse_one("case when x > 0 then 1 else 0.5 end"), kinds), "number")
        self.assertEqual(semantics._kind(sqlglot.parse_one("cast(x as bigint)"), kinds), "integer")
        self.assertEqual(semantics._kind(sqlglot.parse_one("100.0 * count(*)"), kinds), "number")

    def test_unknown_typed_div_gate_and_enabled_switch(self):
        ambig = {"t1": {"a": "integer", "b": "integer"}, "t2": {"a": "text", "b": "number"}}
        r = sqlequiv.check_equivalence(
            "select a / b as q from t1",
            "select (a) / (b) as q from t1",
            ambig,
            "postgres",
            "postgres",
            max_inputs=10,
            prove=False,
        )
        self.assertEqual(r["verdict"], "unverified")
        self.assertTrue(any(n.startswith("integer division not modelled:") for n in r["notes"]))

        semantics.ENABLED = False
        try:
            r_off = sqlequiv.check_equivalence(
                "select a / b as q from t1",
                "select (a) / (b) as q from t1",
                ambig,
                "postgres",
                "postgres",
                max_inputs=10,
                prove=False,
            )
        finally:
            semantics.ENABLED = True
        self.assertEqual(r_off["verdict"], "equivalent")

    def test_witness_units_b1_b2_b3(self):
        wit11 = witness.witness_inputs(W11_SCHEMA, sqlequiv._POOLS, [], W11_OLD, W11_NEW, "duckdb")
        has_w11 = False
        for _, tbls in wit11:
            for row in tbls["invoices"]:
                bm = row.get("billing_month")
                if row.get("status") == "posted" and bm:
                    d = datetime.date.fromisoformat(str(bm)[:10])
                    last = datetime.date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])
                    if row.get("issued_at") == f"{last.isoformat()} 14:30:00":
                        has_w11 = True
        self.assertTrue(has_w11)

        wit14 = witness.witness_inputs(W14_SCHEMA, sqlequiv._POOLS, [], W14_OLD, W14_NEW, "snowflake")
        self.assertTrue(
            any(row.get("invoice_date_raw") == "04/07/2024" for _, tbls in wit14 for row in tbls["supplier_invoices"])
        )

        wit20 = witness.witness_inputs(W20_SCHEMA, sqlequiv._POOLS, [], W20_OLD, W20_NEW, "duckdb")
        self.assertTrue(
            any(
                any(r.get("reason") == "customer_request" and r.get("subscription_id") is None for r in tbls["cancellations"])
                and any(r.get("status") == "active" for r in tbls["subscriptions"])
                for _, tbls in wit20
            )
        )

    def test_end_to_end_w11_w14_w20(self):
        for name, old_sql, new_sql, schema, dialect in (
            ("W11", W11_OLD, W11_NEW, W11_SCHEMA, "duckdb"),
            ("W14", W14_OLD, W14_NEW, W14_SCHEMA, "snowflake"),
            ("W20", W20_OLD, W20_NEW, W20_SCHEMA, "duckdb"),
        ):
            for planner in (False, True):
                with self.subTest(case=name, planner=planner):
                    r = sqlequiv.check_equivalence(
                        old_sql, new_sql, schema, dialect, dialect, max_inputs=200, planner=planner
                    )
                    self.assertEqual(r["verdict"], "different", r.get("detail"))

    def test_set4_r01_r10_no_false_alarm(self):
        # Slow regression test: takes minutes.
        bench_dir = Path(__file__).resolve().parents[1] / "benchmark" / "outside" / "gemini_sets34_22dec"
        frozen_path = bench_dir / "SET4" / "SET4_frozen.json"
        if not frozen_path.is_file():
            self.skipTest(f"missing {frozen_path}")
        if str(bench_dir) not in sys.path:
            sys.path.insert(0, str(bench_dir))
        import run_sets34
        data = json.loads(frozen_path.read_text(encoding="utf-8"))
        cases = data["cases"] if isinstance(data, dict) and "cases" in data else data
        target_ids = {f"R{i:02d}" for i in range(1, 11)}
        r_cases = [c for c in cases if c.get("id") in target_ids]
        self.assertTrue(r_cases, "expected R01-R10 cases in SET4_frozen.json")
        for raw in r_cases:
            c = run_sets34.norm(raw)
            old_sql = run_sets34.inline(c["old"], c["edited"])
            new_sql = run_sets34.inline(c["new"], c["edited"])
            d = c["dialect"]
            r = sqlequiv.check_equivalence(old_sql, new_sql, c["tables"], d, d, max_inputs=200, seed=1337)
            self.assertNotEqual(r["verdict"], "different", f"{c['id']}: {r.get('detail')}")


if __name__ == "__main__":
    unittest.main()
