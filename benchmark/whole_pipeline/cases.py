"""18 multi-file edit scenarios for check_edits.

Written by Claude (Sonnet 5.5) from change patterns in public dbt documentation and style guides (staging -> intermediate
-> mart layering, "refactor" commits that change filters, dedupe, join grain, renames, deleted models), BEFORE the first run.
Same author as the tool: not an independent accuracy number. Not real project history.

expect: overall status and per-model status ("NOTSAME" = anything but SAME, used where the engine may report a broken
reader as UNVERIFIED instead of DIFFERS). `kind` marks controls (expected SAME overall).
"""

SCHEMA = """CREATE TABLE raw_orders (id INT, customer_id INT, amount DOUBLE, status TEXT, created DATE);
CREATE TABLE raw_customers (id INT, name TEXT, region TEXT);
CREATE TABLE raw_payments (order_id INT, amount DOUBLE);
"""

STG = "select id, customer_id, amount, status from raw_orders where status = 'paid'"
MART = "select customer_id, sum(amount) as total from stg_orders group by customer_id"

CASES = [
 dict(id="W01", note="staging filter widened; mart sums it", old={"stg_orders.sql": STG, "mart.sql": MART},
      new={"stg_orders.sql": "select id, customer_id, amount, status from raw_orders where status in ('paid','refunded')"},
      expect=dict(overall="DIFFERS", models={"stg_orders": "DIFFERS", "mart": "DIFFERS"})),
 dict(id="W02", note="staging gains a column; mart selects named columns only",
      old={"stg_orders.sql": STG, "mart.sql": MART},
      new={"stg_orders.sql": "select id, customer_id, amount, status, created from raw_orders where status = 'paid'"},
      expect=dict(overall="DIFFERS", models={"stg_orders": "DIFFERS", "mart": "SAME"})),
 dict(id="W03", note="intermediate model joins payments (many per order); mart sums amount",
      old={"stg_orders.sql": STG, "int_orders.sql": "select o.id, o.customer_id, o.amount from stg_orders o",
           "mart.sql": "select customer_id, sum(amount) as total from int_orders group by customer_id"},
      new={"int_orders.sql": "select o.id, o.customer_id, o.amount from stg_orders o left join raw_payments p on p.order_id = o.id"},
      expect=dict(overall="DIFFERS", models={"int_orders": "DIFFERS", "mart": "DIFFERS"})),
 dict(id="W04", note="staging renames amount and the mart is updated in the same edit",
      old={"stg_orders.sql": STG, "mart.sql": MART},
      new={"stg_orders.sql": "select id, customer_id, amount as amount_usd, status from raw_orders where status = 'paid'",
           "mart.sql": "select customer_id, sum(amount_usd) as total from stg_orders group by customer_id"},
      expect=dict(overall="DIFFERS", models={"stg_orders": "DIFFERS", "mart": "SAME"})),
 dict(id="W05", note="staging renames amount, the mart still reads the old name",
      old={"stg_orders.sql": STG, "mart.sql": MART},
      new={"stg_orders.sql": "select id, customer_id, amount as amount_usd, status from raw_orders where status = 'paid'"},
      expect=dict(overall="DIFFERS", models={"stg_orders": "DIFFERS", "mart": "NOTSAME"})),
 dict(id="W06", note="refactor across two files: CTEs instead of nesting, same logic",
      old={"stg_orders.sql": STG, "mart.sql": MART},
      new={"stg_orders.sql": "with src as (select * from raw_orders), f as (select * from src where status = 'paid') select id, customer_id, amount, status from f",
           "mart.sql": "with s as (select customer_id, amount from stg_orders) select customer_id, sum(amount) as total from s group by customer_id"},
      expect=dict(overall="SAME", models={"stg_orders": "SAME", "mart": "SAME"})),
 dict(id="W07", note="'refactor' swaps status = 'paid' for status <> 'cancelled' (NULL and other statuses behave differently)",
      old={"stg_orders.sql": STG, "mart.sql": MART},
      new={"stg_orders.sql": "select id, customer_id, amount, status from raw_orders where status <> 'cancelled'"},
      expect=dict(overall="DIFFERS", models={"stg_orders": "DIFFERS", "mart": "DIFFERS"})),
 dict(id="W08", note="staging adds a dedupe on id (keeps one row per id)",
      old={"stg_orders.sql": STG, "mart.sql": MART},
      new={"stg_orders.sql": "select id, customer_id, amount, status from (select *, row_number() over (partition by id order by created) rn from raw_orders where status = 'paid') where rn = 1"},
      expect=dict(overall="DIFFERS", models={"stg_orders": "DIFFERS", "mart": "DIFFERS"})),
 dict(id="W09", note="intermediate drops coalesce(amount, 0); mart sums",
      old={"stg_orders.sql": STG, "int_orders.sql": "select id, customer_id, coalesce(amount, 0) as amount from stg_orders",
           "mart.sql": "select customer_id, sum(amount) as total from int_orders group by customer_id"},
      new={"int_orders.sql": "select id, customer_id, amount from stg_orders"},
      expect=dict(overall="DIFFERS", models={"int_orders": "DIFFERS", "mart": "DIFFERS"})),
 dict(id="W10", note="a model is deleted while another still reads it",
      old={"stg_orders.sql": STG, "stg_customers.sql": "select id, name from raw_customers",
           "mart.sql": "select c.name, count(*) n from stg_orders o join stg_customers c on c.id = o.customer_id group by c.name"},
      new={"stg_customers.sql": None},
      expect=dict(overall="DIFFERS", models={"stg_customers": "DIFFERS"})),
 dict(id="W11", note="control: an unused model is deleted",
      old={"stg_orders.sql": STG, "old_unused.sql": "select id from raw_customers", "mart.sql": MART},
      new={"old_unused.sql": None},
      expect=dict(overall="SAME", models={"old_unused": "SAME"})),
 dict(id="W12", note="three-level chain: staging filter reaches the report through an intermediate model",
      old={"stg_orders.sql": STG, "int_cust.sql": "select customer_id, sum(amount) as total from stg_orders group by customer_id",
           "report.sql": "select c.region, sum(i.total) as revenue from int_cust i join raw_customers c on c.id = i.customer_id group by c.region"},
      new={"stg_orders.sql": "select id, customer_id, amount, status from raw_orders where status in ('paid','shipped')"},
      expect=dict(overall="DIFFERS", models={"stg_orders": "DIFFERS", "int_cust": "DIFFERS", "report": "DIFFERS"})),
 dict(id="W13", note="only the mart is edited (its filter); the model it reads is untouched",
      old={"stg_orders.sql": STG, "mart.sql": MART},
      new={"mart.sql": "select customer_id, sum(amount) as total from stg_orders where amount > 0 group by customer_id"},
      expect=dict(overall="DIFFERS", models={"mart": "DIFFERS"})),
 dict(id="W14", note="staging changes the amount (x100, cents); mart only lists distinct customers",
      old={"stg_orders.sql": STG, "mart.sql": "select distinct customer_id from stg_orders"},
      new={"stg_orders.sql": "select id, customer_id, amount * 100 as amount, status from raw_orders where status = 'paid'"},
      expect=dict(overall="DIFFERS", models={"stg_orders": "DIFFERS", "mart": "SAME"})),
 dict(id="W15", note="staging lower-cases region, mart groups by region",
      old={"stg_cust.sql": "select id, name, region from raw_customers",
           "mart.sql": "select region, count(*) n from stg_cust group by region"},
      new={"stg_cust.sql": "select id, name, lower(region) as region from raw_customers"},
      expect=dict(overall="DIFFERS", models={"stg_cust": "DIFFERS", "mart": "DIFFERS"})),
 dict(id="W16", note="control: comments and formatting changed in both files",
      old={"stg_orders.sql": STG, "mart.sql": MART},
      new={"stg_orders.sql": "-- paid orders only\nselect id,\n       customer_id,\n       amount,\n       status\nfrom raw_orders\nwhere status = 'paid'",
           "mart.sql": "/* totals */\nselect customer_id,\n       sum(amount) as total\nfrom stg_orders\ngroup by customer_id"},
      expect=dict(overall="SAME", models={"stg_orders": "SAME", "mart": "SAME"})),
 dict(id="W17", note="control: a new unused model is added",
      old={"stg_orders.sql": STG, "mart.sql": MART},
      new={"new_model.sql": "select id from raw_customers"},
      expect=dict(overall="SAME", models={})),
 dict(id="W18", note="control: edit in one mart leaves an unrelated mart alone",
      old={"stg_orders.sql": STG, "mart_a.sql": MART, "mart_b.sql": "select count(*) n from raw_customers"},
      new={"mart_a.sql": "select customer_id, sum(amount) as total from stg_orders where amount is not null group by customer_id"},
      expect=dict(overall="DIFFERS", models={"mart_a": "DIFFERS"}, absent=["mart_b", "stg_orders"])),
]
