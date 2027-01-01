"""A CTE named like the qualified table it reads (the usual dbt `with orders as (select * from db.sch.orders)`)."""
import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fixwitness import sqlequiv as q  # noqa: E402

SCHEMA = 'create table "sch"."orders" ("id" integer, "amount" double);'


@pytest.mark.needs("duckdb", "sqlglot")
def test_cte_with_same_name_as_qualified_table_runs():
    old = 'with orders as (select * from "db"."sch"."orders") select id, amount from orders where amount > 0'
    new = 'with orders as (select * from "db"."sch"."orders") select id, amount from orders where amount >= 0'
    rec = q.check_equivalence(old, new, q.parse_schema(SCHEMA, "postgres"), "postgres", "postgres", 60, 1)
    assert rec["verdict"] == "different"


@pytest.mark.needs("duckdb", "sqlglot")
def test_cte_with_same_name_equivalent_rewrite():
    old = 'with orders as (select * from "db"."sch"."orders") select id from orders where amount > 0'
    new = 'with orders as (select * from "db"."sch"."orders") select id from orders where not (amount <= 0)'
    rec = q.check_equivalence(old, new, q.parse_schema(SCHEMA, "postgres"), "postgres", "postgres", 60, 1)
    assert rec["verdict"] == "equivalent"
