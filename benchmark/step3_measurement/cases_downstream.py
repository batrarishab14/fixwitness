"""Step 3 downstream-impact cases: 15 AI-style upstream edits that silently change a downstream model, plus 10 safe controls.

Written by Claude (Sonnet 5.5) on 11 Dec 2026, before any fixwitness run, from patterns of "small cleanup / performance / readability"
edits to a staging or intermediate model that a coding agent might make and that still compile and run, but change what a reader
(mart/report) computes. Same author as the tool: not an independent set; not real project history. Nothing here has been run through
fixwitness. Format and runner match benchmark/whole_pipeline (check_edits: old files, new files = changed files only).

kind="break": expect overall DIFFERS and the named downstream model DIFFERS.
kind="control": a safe edit. expect either overall SAME (pure refactor) or overall DIFFERS with the downstream model SAME (upstream
gains an unused column), as written in `expect`.
"""
SCHEMA = """CREATE TABLE raw_orders (id INT, customer_id INT, amount DOUBLE, status TEXT, created DATE);
CREATE TABLE raw_customers (id INT, name TEXT, region TEXT);
CREATE TABLE raw_payments (order_id INT, amount DOUBLE);
"""
STG = "select id, customer_id, amount, status, created from raw_orders where status = 'paid'"
def D(overall, **m): return dict(overall=overall, models=m)
CASES = [
 # ---- breaking upstream edits (15) ----
 dict(id="D01", kind="break", note="stg joins payments 'for enrichment' (many per order); mart sums amount",
      old={"stg_orders.sql": STG, "mart.sql": "select customer_id, sum(amount) t from stg_orders group by customer_id"},
      new={"stg_orders.sql": "select o.id, o.customer_id, o.amount, o.status, o.created from raw_orders o left join raw_payments p on p.order_id = o.id where o.status = 'paid'"},
      expect=D("DIFFERS", stg_orders="DIFFERS", mart="DIFFERS")),
 dict(id="D02", kind="break", note="stg drops 'redundant' DISTINCT; mart counts customers",
      old={"stg_c.sql": "select distinct customer_id from raw_orders", "mart.sql": "select count(*) n from stg_c"},
      new={"stg_c.sql": "select customer_id from raw_orders"}, expect=D("DIFFERS", stg_c="DIFFERS", mart="DIFFERS")),
 dict(id="D03", kind="break", note="stg coalesces null amount to 0; mart averages amount",
      old={"stg_orders.sql": STG, "mart.sql": "select customer_id, avg(amount) a from stg_orders group by customer_id"},
      new={"stg_orders.sql": "select id, customer_id, coalesce(amount, 0) as amount, status, created from raw_orders where status = 'paid'"},
      expect=D("DIFFERS", stg_orders="DIFFERS", mart="DIFFERS")),
 dict(id="D04", kind="break", note="stg rounds amount to whole units for readability; mart sums",
      old={"stg_orders.sql": STG, "mart.sql": "select sum(amount) t from stg_orders"},
      new={"stg_orders.sql": "select id, customer_id, round(amount) as amount, status, created from raw_orders where status = 'paid'"},
      expect=D("DIFFERS", stg_orders="DIFFERS", mart="DIFFERS")),
 dict(id="D05", kind="break", note="stg shifts created by one day 'to local time'; mart groups by day",
      old={"stg_orders.sql": STG, "mart.sql": "select created, count(*) n from stg_orders group by created"},
      new={"stg_orders.sql": "select id, customer_id, amount, status, created + interval 1 day as created from raw_orders where status = 'paid'"},
      expect=D("DIFFERS", stg_orders="DIFFERS", mart="DIFFERS")),
 dict(id="D06", kind="break", note="stg drops the 'unused' amount > 0 filter; mart sums",
      old={"stg_orders.sql": "select id, customer_id, amount, status from raw_orders where amount > 0", "mart.sql": "select customer_id, sum(amount) t from stg_orders group by customer_id"},
      new={"stg_orders.sql": "select id, customer_id, amount, status from raw_orders"}, expect=D("DIFFERS", stg_orders="DIFFERS", mart="DIFFERS")),
 dict(id="D07", kind="break", note="stg renames amount to net_amount and keeps a new column called amount (gross = amount * 1.2)",
      old={"stg_orders.sql": STG, "mart.sql": "select customer_id, sum(amount) t from stg_orders group by customer_id"},
      new={"stg_orders.sql": "select id, customer_id, amount * 1.2 as amount, amount as net_amount, status, created from raw_orders where status = 'paid'"},
      expect=D("DIFFERS", stg_orders="DIFFERS", mart="DIFFERS")),
 dict(id="D08", kind="break", note="int swaps inner join customers for left join; mart counts rows with a region",
      old={"int.sql": "select o.id, c.region from raw_orders o join raw_customers c on c.id = o.customer_id", "mart.sql": "select count(*) n from int"},
      new={"int.sql": "select o.id, c.region from raw_orders o left join raw_customers c on c.id = o.customer_id"}, expect=D("DIFFERS", int="DIFFERS", mart="DIFFERS")),
 dict(id="D09", kind="break", note="dedupe keeps oldest instead of latest row per customer; mart reads the amount",
      old={"int.sql": "select customer_id, amount from (select *, row_number() over (partition by customer_id order by created desc, id desc) rn from raw_orders) where rn = 1",
           "mart.sql": "select sum(amount) t from int"},
      new={"int.sql": "select customer_id, amount from (select *, row_number() over (partition by customer_id order by created asc, id asc) rn from raw_orders) where rn = 1"},
      expect=D("DIFFERS", int="DIFFERS", mart="DIFFERS")),
 dict(id="D10", kind="break", note="stg casts amount to int 'to match the warehouse type'; mart sums",
      old={"stg_orders.sql": STG, "mart.sql": "select sum(amount) t from stg_orders"},
      new={"stg_orders.sql": "select id, customer_id, cast(amount as int) as amount, status, created from raw_orders where status = 'paid'"},
      expect=D("DIFFERS", stg_orders="DIFFERS", mart="DIFFERS")),
 dict(id="D11", kind="break", note="stg union all becomes union 'to be safe'; mart sums",
      old={"stg_all.sql": "select id, amount from raw_orders union all select order_id as id, amount from raw_payments", "mart.sql": "select sum(amount) t from stg_all"},
      new={"stg_all.sql": "select id, amount from raw_orders union select order_id as id, amount from raw_payments"}, expect=D("DIFFERS", stg_all="DIFFERS", mart="DIFFERS")),
 dict(id="D12", kind="break", note="stg filter status = 'paid' becomes status <> 'void'; mart counts",
      old={"stg_orders.sql": STG, "mart.sql": "select count(*) n from stg_orders"},
      new={"stg_orders.sql": "select id, customer_id, amount, status, created from raw_orders where status <> 'void'"}, expect=D("DIFFERS", stg_orders="DIFFERS", mart="DIFFERS")),
 dict(id="D13", kind="break", note="stg casts id to text for a string key; mart takes max(id)",
      old={"stg_orders.sql": "select id, customer_id, amount from raw_orders", "mart.sql": "select max(id) m from stg_orders"},
      new={"stg_orders.sql": "select cast(id as varchar) as id, customer_id, amount from raw_orders"}, expect=D("DIFFERS", stg_orders="DIFFERS", mart="DIFFERS")),
 dict(id="D14", kind="break", note="int grain widened from customer to customer+status; mart counts customers",
      old={"int.sql": "select customer_id, sum(amount) t from raw_orders group by customer_id", "mart.sql": "select count(*) n from int"},
      new={"int.sql": "select customer_id, sum(amount) t from raw_orders group by customer_id, status"}, expect=D("DIFFERS", int="DIFFERS", mart="DIFFERS")),
 dict(id="D15", kind="break", note="two-hop: stg trims nothing but lowercases status; int filters on 'PAID' spelling; mart counts",
      old={"stg_orders.sql": "select id, customer_id, amount, status from raw_orders", "int.sql": "select * from stg_orders where status = 'PAID'", "mart.sql": "select count(*) n from int"},
      new={"stg_orders.sql": "select id, customer_id, amount, lower(status) as status from raw_orders"}, expect=D("DIFFERS", stg_orders="DIFFERS", int="NOTSAME", mart="NOTSAME")),
 # ---- safe controls (10) ----
 dict(id="DC01", kind="control", note="stg reformatted: keywords upper-case, one column per line",
      old={"stg_orders.sql": STG, "mart.sql": "select customer_id, sum(amount) t from stg_orders group by customer_id"},
      new={"stg_orders.sql": "SELECT\n  id,\n  customer_id,\n  amount,\n  status,\n  created\nFROM raw_orders\nWHERE status = 'paid'"}, expect=D("SAME")),
 dict(id="DC02", kind="control", note="stg rewritten with a CTE, same logic",
      old={"stg_orders.sql": STG, "mart.sql": "select count(*) n from stg_orders"},
      new={"stg_orders.sql": "with src as (select * from raw_orders) select id, customer_id, amount, status, created from src where status = 'paid'"}, expect=D("SAME")),
 dict(id="DC03", kind="control", note="inner join spelled join",
      old={"int.sql": "select o.id, c.region from raw_orders o inner join raw_customers c on c.id = o.customer_id", "mart.sql": "select count(*) n from int"},
      new={"int.sql": "select o.id, c.region from raw_orders o join raw_customers c on c.id = o.customer_id"}, expect=D("SAME")),
 dict(id="DC04", kind="control", note="count(*) to count(1) in the intermediate",
      old={"int.sql": "select customer_id, count(*) n from raw_orders group by customer_id", "mart.sql": "select sum(n) t from int"},
      new={"int.sql": "select customer_id, count(1) n from raw_orders group by customer_id"}, expect=D("SAME")),
 dict(id="DC05", kind="control", note="stg gains an unused column; mart reads named columns only",
      old={"stg_orders.sql": STG, "mart.sql": "select customer_id, sum(amount) t from stg_orders group by customer_id"},
      new={"stg_orders.sql": "select id, customer_id, amount, status, created, amount * 2 as amount_x2 from raw_orders where status = 'paid'"}, expect=D("DIFFERS", stg_orders="DIFFERS", mart="SAME")),
 dict(id="DC06", kind="control", note="stg adds an unused derived flag column",
      old={"stg_orders.sql": STG, "mart.sql": "select count(*) n from stg_orders"},
      new={"stg_orders.sql": "select id, customer_id, amount, status, created, amount > 100 as is_large from raw_orders where status = 'paid'"}, expect=D("DIFFERS", stg_orders="DIFFERS", mart="SAME")),
 dict(id="DC07", kind="control", note="in ('paid') written as = 'paid'",
      old={"stg_orders.sql": "select id, customer_id, amount from raw_orders where status in ('paid')", "mart.sql": "select sum(amount) t from stg_orders"},
      new={"stg_orders.sql": "select id, customer_id, amount from raw_orders where status = 'paid'"}, expect=D("SAME")),
 dict(id="DC08", kind="control", note="comment added to upstream model",
      old={"stg_orders.sql": STG, "mart.sql": "select count(*) n from stg_orders"},
      new={"stg_orders.sql": "-- paid orders only\n" + STG}, expect=D("SAME")),
 dict(id="DC09", kind="control", note="new unused model added next to the existing ones",
      old={"stg_orders.sql": STG, "mart.sql": "select count(*) n from stg_orders"},
      new={"stg_unused.sql": "select id from raw_orders"}, expect=D("SAME")),
 dict(id="DC10", kind="control", note="column aliased with 'as' written out and reordered select list does not matter to a mart that names columns",
      old={"stg_orders.sql": "select id, customer_id, amount from raw_orders", "mart.sql": "select customer_id, sum(amount) t from stg_orders group by customer_id"},
      new={"stg_orders.sql": "select id, customer_id as customer_id, amount as amount from raw_orders"}, expect=D("SAME")),
]
