"""Fan-out set (F01-F12): old/new SQL pairs where the new query multiplies rows (join fan-out) or offers a wrong fix.
Written by Claude (Sonnet 5.5) in the fixwitness repo on 8 Dec 2026, BEFORE the first run, from public write-ups found
by web search that day. Same author as the tool; SQL is our rendering of what each source describes (sources rarely give full SQL).
None of the cases is in documented_extra, market23, fresh_set or fresh_set2. Cases were not chosen after seeing results.
Each bug has a control "c": a correct rewrite of the same old query, expected 'equivalent'.
Each case: id, expected, old, new, schema, old_dialect, new_dialect, ordered, source_type, source, note.
"""
def C(id, expected, old, new, schema, src, note=""):
    return dict(id=id, expected=expected, old=old, new=new, schema=schema, old_dialect=None, new_dialect=None,
                ordered=False, source_type="WRITEUP", source=src, note=note)

GF = "https://discuss.google.dev/t/the-problem-of-sql-fanouts/119220"
HO = "https://docs.holistics.io/docs/joins/fan-out-resolution"
MM = "https://unpkg.com/miniml@1.0.19/documentation/fanout.md"
DS = "https://dataskew-pathways-aligned.pages.dev/blog/sql-joins-group-by-warehousing-pitfalls/"
SC = "https://buttondown.com/SystemCraftPress/archive/your-join-is-quietly-doubling-your-numbers/"
BR = "https://getbruin.com/learn/sql-ai-beginner/join-without-breaking/"
LK = "https://docs.cloud.google.com/looker/docs/best-practices/understanding-symmetric-aggregates"

CUS = {"customer": {"customer_id": "integer", "visits": "integer"}, "orders": {"order_id": "integer", "amount": "number", "customer_id": "integer"}}
UO = {"users": {"id": "integer"}, "orders": {"order_id": "integer", "user_id": "integer", "status": "text"}}
OL = {"orders": {"order_id": "integer", "order_total": "number"}, "line_items": {"order_id": "integer", "sku": "text"}}
SH = {"lines": {"order_id": "integer", "revenue": "number"}, "shipments": {"order_id": "integer", "carrier": "text"}}
CLO = {"customers": {"id": "integer", "name": "text"}, "orders": {"id": "integer", "customer_id": "integer", "amount": "number"},
       "line_items": {"order_id": "integer"}}
OI = {"order_items": {"order_id": "integer", "user_id": "integer"}, "users": {"id": "integer", "age": "integer"}}

PRE = "(select customer_id, sum(amount) as amount from orders group by customer_id)"

CASES = [
    C("F01", "different", "select count(*) as n from customer", "select count(*) as n from customer c left join orders o on c.customer_id = o.customer_id",
      CUS, GF, "row count after LEFT JOIN to orders is 4 instead of 3"),
    C("F01c", "equivalent", "select count(*) as n from customer",
      f"select count(*) as n from customer c left join {PRE} o on c.customer_id = o.customer_id", CUS, GF, "pre-aggregated, the source's fix"),
    C("F02", "different", "select sum(visits) as v from customer", "select sum(c.visits) as v from customer c left join orders o on c.customer_id = o.customer_id",
      CUS, GF, "visits summed 10 instead of 8"),
    C("F02c", "equivalent", "select sum(visits) as v from customer",
      f"select sum(c.visits) as v from customer c left join {PRE} o on c.customer_id = o.customer_id", CUS, GF),
    C("F03", "different",
      "select o.status, count(u.id) as n from users u left join (select distinct user_id, status from orders) o on u.id = o.user_id group by o.status",
      "select o.status, count(u.id) as n from users u left join orders o on u.id = o.user_id group by o.status", UO, HO,
      "naive version counts a user once per order"),
    C("F03c", "equivalent",
      "select o.status, count(u.id) as n from users u left join (select distinct user_id, status from orders) o on u.id = o.user_id group by o.status",
      "select o.status, count(u.id) as n from users u left join (select user_id, status from orders group by user_id, status) o on u.id = o.user_id group by o.status", UO, HO),
    C("F04", "different", "select sum(order_total) as revenue from orders",
      "select sum(o.order_total) as revenue from orders o left join line_items l on o.order_id = l.order_id", OL, MM,
      "order_total multiplied by number of line items"),
    C("F04c", "equivalent", "select sum(order_total) as revenue from orders",
      "select sum(o.order_total) as revenue from orders o left join (select distinct order_id from line_items) l on o.order_id = l.order_id", OL, MM),
    C("F05", "different",
      "select count(*) as n from orders o left join line_items l on o.order_id = l.order_id",
      "select count(distinct o.order_id) as n from orders o left join line_items l on o.order_id = l.order_id", OL, MM,
      "COUNT(DISTINCT order_id) offered for a fan-out join: changes the number"),
    C("F05c", "equivalent",
      "select count(*) as n from orders o left join line_items l on o.order_id = l.order_id",
      "select count(*) as n from line_items l right join orders o on o.order_id = l.order_id", OL, MM),
    C("F06", "different",
      "select l.order_id, sum(l.revenue) as r from lines l left join (select order_id, count(*) as n from shipments group by order_id) s on l.order_id = s.order_id group by l.order_id",
      "select l.order_id, sum(l.revenue) as r from lines l left join shipments s on l.order_id = s.order_id group by l.order_id", SH, DS,
      "split shipment duplicates each line, revenue doubles"),
    C("F06c", "equivalent",
      "select l.order_id, sum(l.revenue) as r from lines l left join (select order_id, count(*) as n from shipments group by order_id) s on l.order_id = s.order_id group by l.order_id",
      "select l.order_id, sum(l.revenue) as r from lines l left join (select distinct order_id from shipments) s on l.order_id = s.order_id group by l.order_id", SH, DS),
    C("F07", "different", "select sum(revenue) as r from lines",
      "select sum(l.revenue) as r from lines l left join shipments s on l.order_id = s.order_id", SH, DS,
      "bridge-style many side multiplies the revenue-bearing fact"),
    C("F07c", "equivalent", "select sum(revenue) as r from lines",
      "select sum(l.revenue) as r from lines l where l.order_id is not null or l.order_id is null", SH, DS, "control: trivially true filter"),
    C("F08", "different", "select sum(revenue) as r from lines",
      "select sum(distinct l.revenue) as r from lines l left join shipments s on l.order_id = s.order_id", SH, DS,
      "DISTINCT as a band-aid drops lines that share a revenue value"),
    C("F09", "different",
      "select c.name, sum(o.amount) as total from customers c join (select customer_id, sum(amount) as amount from orders group by customer_id) o on c.id = o.customer_id group by c.name",
      "select c.name, sum(o.amount) as total from customers c join orders o on c.id = o.customer_id join line_items li on li.order_id = o.id group by c.name", CLO, SC,
      "an extra join to line_items repeats each order once per line"),
    C("F09c", "equivalent",
      "select c.name, sum(o.amount) as total from customers c join (select customer_id, sum(amount) as amount from orders group by customer_id) o on c.id = o.customer_id group by c.name",
      "select c.name, sum(o.amount) as total from customers c join orders o on c.id = o.customer_id group by c.name", CLO, SC),
    C("F10", "different",
      "select c.name, sum(o.amount) as total from customers c join orders o on c.id = o.customer_id group by c.name",
      "select c.name, sum(distinct o.amount) as total from customers c join orders o on c.id = o.customer_id group by c.name", CLO, SC,
      "SUM(DISTINCT) stopgap drops two orders of the same amount"),
    C("F10c", "equivalent",
      "select c.name, sum(o.amount) as total from customers c join orders o on c.id = o.customer_id group by c.name",
      "select name, sum(amount) as total from (select c.name, o.amount from customers c join orders o on c.id = o.customer_id) t group by name", CLO, SC),
    C("F11", "different", "select count(*) as n from users", "select count(*) as n from order_items oi left join users u on oi.user_id = u.id",
      {"order_items": OI["order_items"], "users": OI["users"]}, BR + " (inflation check); " + LK, "count after joining the many side"),
    C("F12", "different", "select avg(age) as a from users",
      "select avg(u.age) as a from order_items oi left join users u on oi.user_id = u.id", OI, LK,
      "average age weighted by number of order items instead of per user"),
    C("F12c", "equivalent", "select avg(age) as a from users",
      "select avg(u.age) as a from users u left join (select distinct user_id from order_items) oi on u.id = oi.user_id", OI, LK),
]
