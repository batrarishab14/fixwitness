"""Step 3 order cases: 16 order-only differences + 6 order-not-observable controls.

Written by Claude (Sonnet 5.5) on 11 Dec 2026, before any fixwitness run, from common ways an "edit" changes only the row order
(final ORDER BY key/direction/NULL placement/collation/positional, UNION ALL branch order). Same author as the tool: not an
independent set. Nothing here has been run through fixwitness.

Each case: old/new = one SQL query over SCHEMA (benchmark/whole_pipeline/cases.py).
expect = "ORDER_DIVERGENCE" (same multiset of rows, different row sequence on some input) or "SAME" (control: order is not observable).
Labelling rule used while writing: an order-only case must keep the selected columns, filters and joins identical, so the row multiset
cannot change.
"""
SCHEMA = """CREATE TABLE raw_orders (id INT, customer_id INT, amount DOUBLE, status TEXT, created DATE);
CREATE TABLE raw_customers (id INT, name TEXT, region TEXT);
CREATE TABLE raw_payments (order_id INT, amount DOUBLE);
"""
Q = "select id, customer_id, amount, status from raw_orders"
CASES = [
 dict(id="O01", note="order by amount asc -> desc", old=Q + " order by amount", new=Q + " order by amount desc", expect="ORDER_DIVERGENCE"),
 dict(id="O02", note="order by id asc -> desc", old=Q + " order by id", new=Q + " order by id desc", expect="ORDER_DIVERGENCE"),
 dict(id="O03", note="order by status -> status desc", old=Q + " order by status", new=Q + " order by status desc", expect="ORDER_DIVERGENCE"),
 dict(id="O04", note="nulls first -> nulls last on amount", old=Q + " order by amount nulls first", new=Q + " order by amount nulls last", expect="ORDER_DIVERGENCE"),
 dict(id="O05", note="customers: order by name -> lower(name) (collation)", old="select id, name, region from raw_customers order by name",
      new="select id, name, region from raw_customers order by lower(name)", expect="ORDER_DIVERGENCE"),
 dict(id="O06", note="tie-break direction flipped (customer_id, id -> customer_id, id desc)", old=Q + " order by customer_id, id",
      new=Q + " order by customer_id, id desc", expect="ORDER_DIVERGENCE"),
 dict(id="O07", note="sort key changed from created to id", old="select id, created, amount from raw_orders order by created, id",
      new="select id, created, amount from raw_orders order by id", expect="ORDER_DIVERGENCE"),
 dict(id="O08", note="customers: order by region, name -> name, region", old="select id, name, region from raw_customers order by region, name",
      new="select id, name, region from raw_customers order by name, region", expect="ORDER_DIVERGENCE"),
 dict(id="O09", note="union all branches swapped, no outer order", old="select id, amount from raw_orders union all select order_id, amount from raw_payments",
      new="select order_id as id, amount from raw_payments union all select id, amount from raw_orders", expect="ORDER_DIVERGENCE"),
 dict(id="O10", note="amount desc, id -> amount desc, id desc", old=Q + " order by amount desc, id", new=Q + " order by amount desc, id desc", expect="ORDER_DIVERGENCE"),
 dict(id="O11", note="positional order by 1 -> order by 2", old=Q + " order by 1", new=Q + " order by 2", expect="ORDER_DIVERGENCE"),
 dict(id="O12", note="case priority reversed (paid first -> paid last)",
      old=Q + " order by case when status = 'paid' then 0 else 1 end, id", new=Q + " order by case when status = 'paid' then 1 else 0 end, id", expect="ORDER_DIVERGENCE"),
 dict(id="O13", note="mart sorted by month asc -> desc", old="select date_trunc('month', created) m, sum(amount) t from raw_orders group by 1 order by m",
      new="select date_trunc('month', created) m, sum(amount) t from raw_orders group by 1 order by m desc", expect="ORDER_DIVERGENCE"),
 dict(id="O14", note="order by abs(amount) -> amount", old=Q + " order by abs(amount), id", new=Q + " order by amount, id", expect="ORDER_DIVERGENCE"),
 dict(id="O15", note="grouped result sorted by customer_id -> by total desc",
      old="select customer_id, sum(amount) t from raw_orders group by customer_id order by customer_id",
      new="select customer_id, sum(amount) t from raw_orders group by customer_id order by t desc, customer_id", expect="ORDER_DIVERGENCE"),
 dict(id="O16", note="ORDER BY dropped (old sorted by id, new unspecified order; row multiset identical)", old=Q + " order by id", new=Q,
      expect="ORDER_DIVERGENCE", determinism="ambiguous: new order is implementation-defined; counted as order-only because old order is lost"),
 # controls: order not observable or unchanged
 dict(id="OC01", note="ORDER BY inside a CTE read only by sum()", old="with s as (select amount from raw_orders order by amount) select sum(amount) t from s",
      new="with s as (select amount from raw_orders order by amount desc) select sum(amount) t from s", expect="SAME"),
 dict(id="OC02", note="keyword case and asc written out", old=Q + " order by id", new="SELECT id, customer_id, amount, status FROM raw_orders ORDER BY id ASC", expect="SAME"),
 dict(id="OC03", note="union all branches swapped but outer order by every selected column",
      old="select * from (select id, amount from raw_orders union all select order_id, amount from raw_payments) order by id, amount",
      new="select * from (select order_id as id, amount from raw_payments union all select id, amount from raw_orders) order by id, amount", expect="SAME"),
 dict(id="OC04", note="order by id -> order by id+0", old=Q + " order by id", new=Q + " order by id + 0", expect="SAME"),
 dict(id="OC05", note="subquery order by changed under count(*)", old="select count(*) n from (select id from raw_orders order by id) x",
      new="select count(*) n from (select id from raw_orders order by id desc) x", expect="SAME"),
 dict(id="OC06", note="order by every output column, listed in a different order", old="select id, amount from raw_orders order by id, amount",
      new="select id, amount from raw_orders order by id, amount asc", expect="SAME"),
]
