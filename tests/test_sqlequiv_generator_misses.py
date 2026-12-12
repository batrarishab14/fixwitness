"""Literal-aware fan-out inputs, thresholds on derived expressions and aggregates, and guards for earlier generator fixes.
Cases written by Gemini and reviewed by Claude (same-author, dev-set fixes: M06 and the threshold pairs were seen)."""
import unittest

try:
    import duckdb  # noqa: F401
    import sqlglot  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

if HAVE:
    from fixwitness import sqlequiv

ST = {
    "sales": {"store": "integer", "day": "date", "amt": "number"},
    "traffic": {"store": "integer", "day": "date", "footfall": "integer"},
}


def verdict(old, new, schema):
    return sqlequiv.check_equivalence(old, new, schema)["verdict"]


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class GeneratorMissesAndGuardsTests(unittest.TestCase):
    def test_fanout_with_text_literal(self):
        schema = {
            "accounts": {"user_id": "integer", "account_id": "integer", "region": "text"},
            "ledger_entries": {"account_id": "integer", "region": "text", "entry_type": "text"},
        }
        old = ("select a.user_id, count(*) as n from accounts a where exists (select 1 from ledger_entries l "
               "where l.account_id = a.account_id and l.region = a.region and l.entry_type = 'Refund') group by a.user_id")
        new = ("select a.user_id, count(*) as n from accounts a join ledger_entries l "
               "on l.account_id = a.account_id and l.region = a.region where l.entry_type = 'Refund' group by a.user_id")
        ctrl = ("select a.user_id, count(*) as n from accounts a join (select distinct account_id, region from ledger_entries "
                "where entry_type = 'Refund') l on l.account_id = a.account_id and l.region = a.region group by a.user_id")
        self.assertEqual(verdict(old, new, schema), "different")
        self.assertEqual(verdict(old, ctrl, schema), "equivalent")

    def test_fanout_with_date_literal(self):
        schema = {"shipments": {"shipment_id": "integer", "hub": "text"},
                  "packages": {"shipment_id": "integer", "hub": "text", "shipped": "date"}}
        old = ("select count(*) as n from shipments s where exists (select 1 from packages i "
               "where i.shipment_id = s.shipment_id and i.hub = s.hub and i.shipped >= '2024-03-01')")
        new = ("select count(*) as n from shipments s join packages i on i.shipment_id = s.shipment_id and i.hub = s.hub "
               "where i.shipped >= '2024-03-01'")
        ctrl = ("select count(*) as n from shipments s join (select distinct shipment_id, hub from packages "
                "where shipped >= '2024-03-01') i on i.shipment_id = s.shipment_id and i.hub = s.hub")
        self.assertEqual(verdict(old, new, schema), "different")
        self.assertEqual(verdict(old, ctrl, schema), "equivalent")

    def test_threshold_on_expression(self):
        schema = {"orders": {"order_id": "integer", "amount": "number"}}
        s = "select order_id from orders where "
        self.assertEqual(verdict(s + "round(amount) >= 1000", s + "round(amount) >= 2000", schema), "different")
        self.assertEqual(verdict(s + "amount * 2 > 50", s + "amount * 2 > 60", schema), "different")
        # equivalent for NULL too: both sides are UNKNOWN when amount is NULL
        self.assertEqual(verdict(s + "round(amount) >= 1000", s + "1000 <= round(amount)", schema), "equivalent")

    def test_threshold_on_aggregate(self):
        schema = {"orders": {"order_id": "integer", "amount": "number"}}
        s = "select order_id from orders group by order_id having "
        self.assertEqual(verdict(s + "sum(amount) > 1000", s + "sum(amount) > 1500", schema), "different")
        self.assertEqual(verdict(s + "count(*) > 3", s + "count(*) > 5", schema), "different")
        self.assertEqual(verdict(s + "sum(amount) > 1000", s + "1000 < sum(amount)", schema), "equivalent")

    def test_prefix_preserved_and_capped_at_40(self):
        keys = sqlequiv.join_key_classes(ST)
        base = sqlequiv.generate_inputs(ST, join_keys=keys)
        trig = sqlequiv.generate_inputs(ST, dates=["2024-04-10"], strings=["promo_tier"], join_keys=keys,
                                        bounds=[("amt", 1200)], agg_thresholds=[("sum", "amt", "GT", 1200)])
        self.assertGreater(len(trig), len(base))  # bounds/dates/strings add their own targeted inputs before the appended ones
        extra = sqlequiv.generate_inputs(ST, join_keys=keys, agg_thresholds=[("sum", "amt", "GT", 1200)])
        self.assertEqual([i.label for i in extra][:len(base)], [i.label for i in base])
        self.assertLessEqual(len(extra) - len(base), 40)
        self.assertTrue(extra[-1].label.endswith("(agg boundary)"))

    def test_regression_guards(self):
        self.assertEqual(verdict("select order_id from orders where amount between 10 and 20",
                                 "select order_id from orders where amount between 10 and 30",
                                 {"orders": {"order_id": "integer", "amount": "number"}}), "different")
        self.assertEqual(verdict("select id, v from t",
                                 "select id, v from (select *, row_number() over (partition by id order by v) rn from t) where rn = 1",
                                 {"t": {"id": "integer", "v": "integer"}}), "different")
        e08_old = "select sum(t.footfall) as visitors from sales s join traffic t on s.store = t.store and s.day = t.day"
        e08_new = "select sum(t.footfall) as visitors from traffic t where exists (select 1 from sales s where s.store = t.store and s.day = t.day)"
        e08c = "select sum(t.footfall) as visitors from traffic t join (select distinct store, day from sales) s on s.store = t.store and s.day = t.day"
        e09 = "select sum(distinct t.footfall) as visitors from sales s join traffic t on s.store = t.store and s.day = t.day"
        self.assertEqual(verdict(e08_old, e08_new, ST), "different")
        self.assertEqual(verdict(e08_new, e09, ST), "different")
        self.assertEqual(verdict(e08_new, e08c, ST), "equivalent")


if __name__ == "__main__":
    unittest.main()
