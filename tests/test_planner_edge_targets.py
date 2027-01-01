"""Planner edge targets: MIN/MAX spread groups, LIMIT ties and padded string literals (planner only)."""
import unittest

import pytest

from fixwitness import planner, sqlequiv


class PadTargetsTest(unittest.TestCase):
    @pytest.mark.needs("sqlglot")
    def test_padded_and_upper_copies_for_a_compared_literal(self):
        schema = {"payments": {"payment_id": "integer", "payment_method": "text"}}
        sql = "with s as (select trim(payment_method) as payment_method from payments) select * from s where payment_method = 'wire'"
        vals = {t.value for t in planner.pad_targets(schema, sql, sql, "duckdb")}
        self.assertEqual(vals, {" wire", "wire ", "WIRE"})

    def test_no_targets_for_non_text_columns(self):
        schema = {"t": {"code": "integer"}}
        self.assertEqual(planner.pad_targets(schema, "select * from t where code = '1'", "select 1", "duckdb"), [])


class TieInputsTest(unittest.TestCase):
    schema = {"products": {"product_id": "integer", "unit_price": "number", "active": "boolean"}}

    def test_same_order_by_plants_nothing(self):
        sql = "select product_id from products order by unit_price desc limit 5"
        self.assertEqual(planner.tie_inputs(self.schema, None, None, sql, sql, "duckdb",
                                            {"products": [{"product_id": 1, "unit_price": 2.0, "active": True}]}), [])

    @pytest.mark.needs("duckdb", "sqlglot")
    def test_dropped_tie_break_is_caught_with_planner_on(self):
        old = "select product_id from products where active = true order by unit_price desc, product_id asc limit 5"
        new = "select product_id from products where active = true order by unit_price desc limit 5"
        rec = sqlequiv.check_equivalence(old, new, self.schema, old_dialect="duckdb", new_dialect="duckdb", planner=True)
        self.assertEqual(rec["verdict"], "different")


class SpreadGroupTest(unittest.TestCase):
    @pytest.mark.needs("duckdb", "sqlglot")
    def test_max_to_min_in_having_is_caught_with_planner_on(self):
        schema = {"invoices": {"invoice_id": "integer", "account_id": "integer", "days_to_pay": "integer"}}
        old = "select account_id from invoices group by account_id having max(days_to_pay) <= 30"
        new = "select account_id from invoices group by account_id having min(days_to_pay) <= 30"
        rec = sqlequiv.check_equivalence(old, new, schema, old_dialect="duckdb", new_dialect="duckdb", planner=True)
        self.assertEqual(rec["verdict"], "different")

    @pytest.mark.needs("duckdb", "sqlglot")
    def test_identical_queries_stay_equivalent(self):
        schema = {"invoices": {"invoice_id": "integer", "account_id": "integer", "days_to_pay": "integer"}}
        sql = "select account_id from invoices group by account_id having max(days_to_pay) <= 30"
        rec = sqlequiv.check_equivalence(sql, sql, schema, old_dialect="duckdb", new_dialect="duckdb", planner=True)
        self.assertEqual(rec["verdict"], "equivalent")


if __name__ == "__main__":
    unittest.main()
