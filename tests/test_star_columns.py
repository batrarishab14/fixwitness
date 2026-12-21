"""Tests for SELECT * handling: by-name comparison, project column expansion, and derived-table star resolution."""
import json
import tempfile
import unittest
from pathlib import Path

from fixwitness import sqlequiv, starcols
from fixwitness.equiv.types import Table, compare_tables
from fixwitness.standalone import verify_sql

try:
    import sqlglot  # noqa: F401
except ImportError:
    sqlglot = None
try:
    import duckdb  # noqa: F401
except ImportError:
    duckdb = None

CUSTOMERS_OLD = (
    "select customers.*, s.n "
    "from (select * from stg_customers) customers "
    "left join (select customer_id, count(*) as n from stg_orders group by 1) s "
    "on customers.customer_id = s.customer_id"
)
CUSTOMERS_NEW = (
    "select c.customer_id, c.customer_name, s.n "
    "from stg_customers c "
    "left join (select customer_id, count(*) as n from stg_orders group by 1) s "
    "on c.customer_id = s.customer_id"
)
STG_PRODUCTS_SQL = (
    "with\n"
    "source as (select * from {{ source('ecom', 'raw_products') }}),\n"
    "renamed as (\n"
    "    select\n"
    "        sku as product_id,\n"
    "        name as product_name,\n"
    "        type as product_type,\n"
    "        description as product_description,\n"
    "        {{ cents_to_dollars('price') }} as product_price,\n"
    "        coalesce(type = 'jaffle', false) as is_food_item,\n"
    "        coalesce(type = 'beverage', false) as is_drink_item\n"
    "    from source\n"
    ")\n"
    "select * from renamed\n"
)
STG_ORDERS_SQL = (
    "with\n"
    "source as (select * from {{ source('ecom', 'raw_orders') }}),\n"
    "renamed as (\n"
    "    select\n"
    "        id as order_id,\n"
    "        store_id as location_id,\n"
    "        customer as customer_id,\n"
    "        subtotal as subtotal_cents,\n"
    "        tax_paid as tax_paid_cents,\n"
    "        order_total as order_total_cents,\n"
    "        {{ cents_to_dollars('subtotal') }} as subtotal,\n"
    "        {{ cents_to_dollars('tax_paid') }} as tax_paid,\n"
    "        {{ cents_to_dollars('order_total') }} as order_total,\n"
    "        {{ dbt.date_trunc('day','ordered_at') }} as ordered_at\n"
    "    from source\n"
    ")\n"
    "select * from renamed\n"
)


class TestStarColumns(unittest.TestCase):
    def test_b_compare_tables_by_name(self):
        t1 = Table(["customer_name", "customer_id", "n"], [("ada", 1, 2), ("grace", 2, 3)])
        t2 = Table(["customer_id", "customer_name", "n"], [(2, "grace", 3), (1, "ada", 2)])
        self.assertEqual(compare_tables(t1, t2, columns_by_name=True), [])
        self.assertTrue(compare_tables(t1, t2, columns_by_name=False))
        dropped = Table(["customer_id", "n"], [(1, 2), (2, 3)])
        d_by_name = compare_tables(t1, dropped, columns_by_name=True)
        self.assertTrue(d_by_name)
        self.assertIn("output column names changed", d_by_name[0].detail)
        self.assertIn("customer_name", d_by_name[0].detail)
        self.assertNotIn("customer_id", d_by_name[0].detail)
        self.assertTrue(compare_tables(t1, dropped, columns_by_name=False))
        dup1 = Table(["a", "A"], [(1, 2)])
        dup2 = Table(["a", "A"], [(1, 2)])
        self.assertTrue(compare_tables(dup1, dup2, columns_by_name=True))

    @unittest.skipUnless(sqlglot and duckdb, "requires sqlglot and duckdb")
    def test_a_customers_false_alarm_pass_by_name(self):
        # Expected: PASS with "column order not compared" because new names both stg_customers columns
        # (so inference succeeds) while old outputs customers.* over inferred stg_customers.
        rec = verify_sql(CUSTOMERS_OLD, CUSTOMERS_NEW, dialect="duckdb", max_cases=30, seed=7)
        self.assertNotEqual(rec["status"], "FAIL_DIVERGENCE")
        self.assertEqual(rec["status"], "PASS")
        self.assertTrue(rec.get("columns_by_name"))
        self.assertTrue(any("column order not compared" in n for n in rec.get("notes", [])))
        ok, msg = sqlequiv.replay_proof(rec)
        self.assertTrue(ok, msg)

    @unittest.skipUnless(sqlglot and duckdb, "requires sqlglot and duckdb")
    def test_c_dropped_column_still_caught(self):
        schema = {"stg_customers": {"customer_id": "integer", "customer_name": "text"}, "stg_orders": {"customer_id": "integer"}}
        new_drop = (
            "select c.customer_id, s.n from stg_customers c "
            "left join (select customer_id, count(*) as n from stg_orders group by 1) s "
            "on c.customer_id = s.customer_id"
        )
        rec = sqlequiv.check_equivalence(CUSTOMERS_OLD, new_drop, schema, "duckdb", "duckdb", 30, 7, columns_by_name=True)
        self.assertEqual(rec["verdict"], "different")
        self.assertIn("customer_name", rec["detail"])
        with tempfile.TemporaryDirectory() as tmp:
            m = Path(tmp) / "models"
            m.mkdir()
            (m / "stg_customers.sql").write_text("select id as customer_id, name as customer_name from raw_customers", encoding="utf-8")
            vrec = verify_sql(CUSTOMERS_OLD, new_drop, dialect="duckdb", max_cases=30, seed=7, project_old=tmp, project_new=tmp)
            self.assertEqual(vrec["status"], "FAIL_DIVERGENCE")
            self.assertIn("customer_name", vrec["detail"])

    @unittest.skipUnless(sqlglot and duckdb, "requires sqlglot and duckdb")
    def test_d_value_change_still_caught(self):
        new_bad = CUSTOMERS_NEW.replace("s.n", "s.n + 1 as n")
        rec = verify_sql(CUSTOMERS_OLD, new_bad, dialect="duckdb", max_cases=30, seed=7)
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE")

    @unittest.skipUnless(sqlglot, "requires sqlglot")
    def test_e_starcols_expand_file_and_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            m = Path(tmp) / "models"
            m.mkdir()
            (m / "stg_products.sql").write_text(STG_PRODUCTS_SQL, encoding="utf-8")
            products_sql = "select * from {{ ref('stg_products') }}"
            (m / "products.sql").write_text(products_sql, encoding="utf-8")
            got = starcols.expand(tmp, tmp, None, "products", products_sql)
            self.assertEqual(
                got,
                {"stg_products": ["product_id", "product_name", "product_type", "product_description", "product_price", "is_food_item", "is_drink_item"]},
            )
        manifest = {
            "nodes": {
                "model.pkg.other_dim": {
                    "resource_type": "model",
                    "name": "other_dim",
                    "columns": {"z_col": {"name": "z_col", "data_type": "text"}, "a_col": {"name": "a_col", "data_type": "int"}},
                }
            }
        }
        self.assertEqual(starcols.expand(None, None, manifest, None, "select * from other_dim"), {"other_dim": ["z_col", "a_col"]})

    @unittest.skipUnless(sqlglot, "requires sqlglot")
    def test_f_unresolved_star_needs_schema_and_template(self):
        manifest = {"sources": {"source.pkg.raw.raw_events": {"resource_type": "source", "name": "raw_events", "identifier": "raw_events", "columns": {}}}}
        self.assertEqual(starcols.expand(None, None, manifest, None, "select * from raw_events"), {"raw_events": None})
        with tempfile.TemporaryDirectory() as tmp:
            mpath = Path(tmp) / "manifest.json"
            tmpl = Path(tmp) / "schema_template.sql"
            mpath.write_text(json.dumps(manifest), encoding="utf-8")
            rec = verify_sql("select * from raw_events", "select * from raw_events", dialect="duckdb", manifest_old=str(mpath), emit_schema_template=str(tmpl))
            self.assertEqual(rec["status"], "NEEDS_SCHEMA")
            self.assertIn("Fix: add the columns to the model's yml or pass --schema FILE", rec["detail"])
            self.assertIn(str(tmpl), rec["detail"])
            self.assertTrue(tmpl.is_file())
            body = tmpl.read_text(encoding="utf-8")
            self.assertIn("CREATE TABLE raw_events", body)
            self.assertIn("/* kind */", body)
            self.assertTrue(sqlglot.parse(body, read="duckdb"))

    @unittest.skipUnless(sqlglot and duckdb, "requires sqlglot and duckdb")
    def test_g_orders_derived_table_star(self):
        old_sql = (
            "with orders as (select * from stg_orders), order_items as (select * from order_items), "
            "order_items_summary as (select order_id, sum(supply_cost) as order_cost, sum(product_price) as order_items_subtotal, "
            "count(order_item_id) as count_order_items, sum(case when is_food_item then 1 else 0 end) as count_food_items, "
            "sum(case when is_drink_item then 1 else 0 end) as count_drink_items from order_items group by 1), "
            "compute_booleans as (select orders.*, order_items_summary.order_cost, order_items_summary.order_items_subtotal, "
            "order_items_summary.count_food_items, order_items_summary.count_drink_items, order_items_summary.count_order_items, "
            "order_items_summary.count_food_items > 0 as is_food_order, order_items_summary.count_drink_items > 0 as is_drink_order "
            "from orders left join order_items_summary on orders.order_id = order_items_summary.order_id), "
            "customer_order_count as (select *, row_number() over (partition by customer_id order by ordered_at asc) as customer_order_number "
            "from compute_booleans) select * from customer_order_count"
        )
        new_sql = (
            "with order_items_summary as (select order_id, sum(supply_cost) as order_cost, sum(product_price) as order_items_subtotal, "
            "count(order_item_id) as count_order_items, sum(case when is_food_item then 1 else 0 end) as count_food_items, "
            "sum(case when is_drink_item then 1 else 0 end) as count_drink_items from order_items group by 1) "
            "select orders.*, order_items_summary.order_cost, order_items_summary.order_items_subtotal, "
            "order_items_summary.count_food_items, order_items_summary.count_drink_items, order_items_summary.count_order_items, "
            "order_items_summary.count_food_items > 0 as is_food_order, order_items_summary.count_drink_items > 0 as is_drink_order, "
            "row_number() over (partition by orders.customer_id order by orders.ordered_at asc) as customer_order_number "
            "from stg_orders as orders left join order_items_summary on orders.order_id = order_items_summary.order_id"
        )
        with tempfile.TemporaryDirectory() as tmp:
            stg = Path(tmp) / "models" / "staging"
            stg.mkdir(parents=True)
            (stg / "stg_orders.sql").write_text(STG_ORDERS_SQL, encoding="utf-8")
            rec = verify_sql(old_sql, new_sql, dialect="duckdb", max_cases=30, seed=7, project_old=tmp, project_new=tmp)
            self.assertNotIn("not found in derived table compute_booleans", str(rec.get("detail", "")))
            self.assertNotIn("not found in derived table compute_booleans", str(rec.get("blockers", "")))
            self.assertNotEqual(rec["status"], "FAIL_DIVERGENCE")

    @unittest.skipUnless(sqlglot and duckdb, "requires sqlglot and duckdb")
    def test_h_default_columns_by_name_false_unchanged(self):
        schema = {"t": {"a": "integer", "b": "integer"}}
        pairs = [
            ("select a, b from t", "select a, b from t"),
            ("select a, b from t", "select b, a from t"),
            ("select a, sum(b) as s from t group by a", "select a, sum(b) as s from t group by a"),
        ]
        for old_q, new_q in pairs:
            r_def = sqlequiv.check_equivalence(old_q, new_q, schema, "duckdb", "duckdb", 30, 7)
            r_off = sqlequiv.check_equivalence(old_q, new_q, schema, "duckdb", "duckdb", 30, 7, columns_by_name=False)
            r_def.pop("elapsed_ms", None)
            r_off.pop("elapsed_ms", None)
            self.assertEqual(r_def, r_off)
            self.assertNotIn("columns_by_name", r_def)
        self.assertEqual(sqlequiv.check_equivalence(pairs[1][0], pairs[1][1], schema, "duckdb", "duckdb", 30, 7)["verdict"], "different")

