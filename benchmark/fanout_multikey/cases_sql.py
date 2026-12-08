"""Multi-column-key fan-out set (M01-M12): old/new SQL pairs where the new query joins on TWO columns and multiplies rows
(or offers a wrong fix). Written by Claude (Sonnet 5.5) on 8 Dec 2026, BEFORE the first run.
Same author as the tool. IMPORTANT about sources: the public write-ups below describe the fan-out PATTERN, but their own
queries join on ONE column (the pages were checked: Metabase, prachub, getgalaxy, cursa have no multi-column join example;
prachub only mentions (order_id, line_number) as a grain). The two-column key, table and column names are OUR rendering,
chosen to mirror the grain those pages name. So this is "documented patterns on composite keys", not documented composite-key incidents.
Each bug has a control "c": a correct rewrite of the old query, expected 'equivalent'.
Each case: id, expected, old, new, schema, old_dialect, new_dialect, ordered, source_type, source, note.
"""
def C(id, expected, old, new, schema, src, note=""):
    return dict(id=id, expected=expected, old=old, new=new, schema=schema, old_dialect=None, new_dialect=None,
                ordered=False, source_type="PATTERN", source=src, note=note)

PR = "https://prachub.com/learning/sql-for-data-interviews/what-one-row-means"
CU = "https://cursa.app/en/page/avoiding-duplicate-explosions-one-to-many-traps-pre-aggregation-and-de-duping"
GX = "https://www.getgalaxy.io/learn/glossary/why-is-my-join-returning-duplicates"
HO = "https://docs.holistics.io/docs/joins/fan-out-resolution"
MM = "https://unpkg.com/miniml@1.0.19/documentation/fanout.md"
BR = "https://getbruin.com/learn/sql-ai-beginner/join-without-breaking/"
SC = "https://buttondown.com/SystemCraftPress/archive/your-join-is-quietly-doubling-your-numbers/"

LR = {"lines": {"order_id": "integer", "line_number": "integer", "qty": "integer"},
      "returns": {"order_id": "integer", "line_number": "integer", "reason": "text"}}
BE = {"budget": {"dept": "text", "month": "integer", "amt": "number"}, "expenses": {"dept": "text", "month": "integer", "cost": "number"}}
OPS = {"orders": {"customer_id": "integer", "order_id": "integer", "total": "number"},
       "payments": {"customer_id": "integer", "order_id": "integer", "paid": "number"},
       "shipments": {"customer_id": "integer", "order_id": "integer", "pkg": "text"}}
OSD = {"orders": {"order_id": "integer", "order_date": "date", "amount": "number"},
       "shipments": {"order_id": "integer", "order_date": "date", "pkg": "text"}}
OCU = {"orders": {"customer_id": "integer", "region": "text", "amount": "number"},
       "customers": {"customer_id": "integer", "region": "text", "src": "text"}}
OIW = {"orders": {"customer_id": "integer", "order_id": "integer", "warehouse": "text"},
       "order_items": {"order_id": "integer", "warehouse": "text", "category": "text"}}
CSL = {"customers": {"id": "integer", "region": "text"}, "status_log": {"customer_id": "integer", "region": "text", "is_current": "boolean"}}
UOT = {"users": {"id": "integer", "tenant": "text"}, "orders": {"user_id": "integer", "tenant": "text", "status": "text"}}
OIS = {"orders": {"order_id": "integer", "store_id": "integer"}, "order_items": {"order_id": "integer", "store_id": "integer"}}
CO = {"customers": {"cid": "integer", "region": "text"}, "orders": {"cid": "integer", "region": "text", "amount": "number"}}

CASES = [
    C("M01", "different", "select sum(qty) as q from lines",
      "select sum(l.qty) as q from lines l left join returns r on l.order_id = r.order_id and l.line_number = r.line_number", LR, PR + " (grain (order_id, line_number)); " + MM),
    C("M01c", "equivalent", "select sum(qty) as q from lines",
      "select sum(l.qty) as q from lines l left join (select distinct order_id, line_number from returns) r on l.order_id = r.order_id and l.line_number = r.line_number", LR, PR),
    C("M02", "different", "select sum(amt) as a from budget",
      "select sum(b.amt) as a from budget b left join expenses e on b.dept = e.dept and b.month = e.month", BE, MM + " (parent measure summed over many-side join)"),
    C("M02c", "equivalent", "select sum(amt) as a from budget",
      "select sum(b.amt) as a from budget b left join (select dept, month, sum(cost) as cost from expenses group by dept, month) e on b.dept = e.dept and b.month = e.month", BE, MM),
    C("M03", "different", "select sum(total) as t from orders",
      "select sum(o.total) as t from orders o left join payments p on o.customer_id = p.customer_id and o.order_id = p.order_id "
      "left join shipments s on o.customer_id = s.customer_id and o.order_id = s.order_id", OPS, CU + " (two one-to-many joins multiply)"),
    C("M03c", "equivalent", "select sum(total) as t from orders",
      "select sum(o.total) as t from orders o left join (select customer_id, order_id, sum(paid) as paid from payments group by customer_id, order_id) p on o.customer_id = p.customer_id and o.order_id = p.order_id "
      "left join (select customer_id, order_id, count(*) as n from shipments group by customer_id, order_id) s on o.customer_id = s.customer_id and o.order_id = s.order_id", OPS, CU),
    C("M04", "different", "select sum(amount) as a from orders",
      "select sum(distinct o.amount) as a from orders o left join shipments s on o.order_id = s.order_id and o.order_date = s.order_date", OSD, PR + " (SUM(DISTINCT) patch)"),
    C("M05", "different", "select sum(amount) as a from orders",
      "select sum(o.amount) as a from orders o left join customers c on o.customer_id = c.customer_id and o.region = c.region", OCU, PR + " (duplicate customer rows)"),
    C("M05c", "equivalent", "select sum(amount) as a from orders",
      "select sum(o.amount) as a from orders o left join (select customer_id, region, max(src) as src from customers group by customer_id, region) c on o.customer_id = c.customer_id and o.region = c.region", OCU, PR),
    C("M06", "different",
      "select o.customer_id, count(*) as n from orders o where exists (select 1 from order_items i where i.order_id = o.order_id and i.warehouse = o.warehouse and i.category = 'Books') group by o.customer_id",
      "select o.customer_id, count(*) as n from orders o join order_items i on i.order_id = o.order_id and i.warehouse = o.warehouse where i.category = 'Books' group by o.customer_id", OIW, CU + " (semi-join patterns)"),
    C("M06c", "equivalent",
      "select o.customer_id, count(*) as n from orders o where exists (select 1 from order_items i where i.order_id = o.order_id and i.warehouse = o.warehouse and i.category = 'Books') group by o.customer_id",
      "select o.customer_id, count(*) as n from orders o join (select distinct order_id, warehouse from order_items where category = 'Books') i on i.order_id = o.order_id and i.warehouse = o.warehouse group by o.customer_id", OIW, CU),
    C("M07", "different",
      "select count(*) as n from customers c where exists (select 1 from status_log s where s.customer_id = c.id and s.region = c.region)",
      "select count(*) as n from customers c join status_log s on s.customer_id = c.id and s.region = c.region", CSL, GX + " (history rows look like duplicates)"),
    C("M07c", "equivalent",
      "select count(*) as n from customers c where exists (select 1 from status_log s where s.customer_id = c.id and s.region = c.region)",
      "select count(*) as n from customers c join (select distinct customer_id, region from status_log) s on s.customer_id = c.id and s.region = c.region", CSL, GX),
    C("M08", "different",
      "select o.status, count(u.id) as n from users u left join (select distinct user_id, tenant, status from orders) o on u.id = o.user_id and u.tenant = o.tenant group by o.status",
      "select o.status, count(u.id) as n from users u left join orders o on u.id = o.user_id and u.tenant = o.tenant group by o.status", UOT, HO),
    C("M08c", "equivalent",
      "select o.status, count(u.id) as n from users u left join (select distinct user_id, tenant, status from orders) o on u.id = o.user_id and u.tenant = o.tenant group by o.status",
      "select o.status, count(u.id) as n from users u left join (select user_id, tenant, status from orders group by user_id, tenant, status) o on u.id = o.user_id and u.tenant = o.tenant group by o.status", UOT, HO),
    C("M09", "different",
      "select o.order_date, sum(o.amount) as a from orders o left join (select order_id, order_date, count(*) as pkgs from shipments group by order_id, order_date) s on o.order_id = s.order_id and o.order_date = s.order_date group by o.order_date",
      "select o.order_date, sum(o.amount) as a from orders o left join shipments s on o.order_id = s.order_id and o.order_date = s.order_date group by o.order_date", OSD, PR + " (revenue inflated by packages)"),
    C("M09c", "equivalent",
      "select o.order_date, sum(o.amount) as a from orders o left join (select order_id, order_date, count(*) as pkgs from shipments group by order_id, order_date) s on o.order_id = s.order_id and o.order_date = s.order_date group by o.order_date",
      "select o.order_date, sum(o.amount) as a from orders o left join (select distinct order_id, order_date from shipments) s on o.order_id = s.order_id and o.order_date = s.order_date group by o.order_date", OSD, PR),
    C("M10", "different", "select count(*) as n from orders",
      "select count(*) as n from orders o left join order_items i on o.order_id = i.order_id and o.store_id = i.store_id", OIS, BR + " (inflation check)"),
    C("M10c", "equivalent", "select count(*) as n from orders",
      "select count(*) as n from orders o left join (select distinct order_id, store_id from order_items) i on o.order_id = i.order_id and o.store_id = i.store_id", OIS, BR),
    C("M11", "different",
      "select count(*) as n from lines l left join returns r on l.order_id = r.order_id and l.line_number = r.line_number",
      "select count(distinct l.order_id) as n from lines l left join returns r on l.order_id = r.order_id and l.line_number = r.line_number", LR, MM + " (COUNT(DISTINCT) changes the number)"),
    C("M12", "different",
      "select c.cid, sum(o.amount) as t from customers c join orders o on c.cid = o.cid and c.region = o.region group by c.cid",
      "select c.cid, sum(distinct o.amount) as t from customers c join orders o on c.cid = o.cid and c.region = o.region group by c.cid", CO, SC + " (SUM(DISTINCT) stopgap)"),
    C("M12c", "equivalent",
      "select c.cid, sum(o.amount) as t from customers c join orders o on c.cid = o.cid and c.region = o.region group by c.cid",
      "select cid, sum(amount) as t from (select c.cid, o.amount from customers c join orders o on c.cid = o.cid and c.region = o.region) x group by cid", CO, SC),
]
