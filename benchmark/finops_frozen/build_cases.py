"""Writes cases/<id>/{old,new}.sql and manifest.json. Authored by Claude (Sonnet 5.5), 11 Dec 2026."""
import json, os
S="Claude-authored, patterned on documented failure classes; not mined from a real commit"
C=[]
def add(id,exp,flag,old,new,why):
    C.append(dict(id=id,expected_flag=exp,flag_class=flag,old=old,new=new,why=why,source=S,author="Claude (Sonnet 5.5), 11 Dec 2026"))
O="SELECT o.id, o.amount, c.name FROM orders o JOIN customers c ON c.id = o.customer_id"
# positives: cartesian
add("P01","CROSS_PRODUCT","cartesian",O,"SELECT o.id, o.amount, c.name FROM orders o, customers c","join condition lost in rewrite to comma join")
add("P02","CROSS_PRODUCT","cartesian","SELECT c.region, SUM(o.amount) s FROM orders o JOIN customers c ON c.id=o.customer_id GROUP BY c.region","SELECT c.region, SUM(o.amount) s FROM orders o JOIN customers c ON 1=1 GROUP BY c.region","ON 1=1 placeholder left in")
add("P03","CROSS_PRODUCT","cartesian","SELECT o.id, SUM(o.amount) OVER () AS total FROM orders o","SELECT o.id, t.total FROM orders o CROSS JOIN (SELECT SUM(amount) total FROM orders) t CROSS JOIN customers c","extra CROSS JOIN customers added with a total join")
add("P04","CROSS_PRODUCT","cartesian","SELECT o.id, a.city FROM orders o JOIN addresses a ON a.customer_id=o.customer_id","SELECT o.id, a.city FROM orders o, addresses a WHERE o.status = 'a'","condition on the wrong table, no key join")
# positives: fan-out
add("P05","FAN_OUT","fan_out","SELECT customer_id, SUM(amount) s FROM orders GROUP BY customer_id","SELECT o.customer_id, SUM(o.amount) s FROM orders o LEFT JOIN addresses a ON a.customer_id=o.customer_id GROUP BY o.customer_id","left join to non-unique addresses inflates SUM")
add("P06","FAN_OUT","fan_out","SELECT status, COUNT(DISTINCT id) n FROM orders GROUP BY status","SELECT o.status, COUNT(DISTINCT o.id) n FROM orders o JOIN order_items i ON i.order_id=o.id GROUP BY o.status","join to line items masked by COUNT(DISTINCT)")
add("P07","FAN_OUT","fan_out","SELECT DISTINCT customer_id FROM orders WHERE amount > 40","SELECT DISTINCT o1.customer_id FROM orders o1 JOIN orders o2 ON o2.customer_id=o1.customer_id WHERE o1.amount > 40","self-join on non-unique key masked by DISTINCT")
add("P08","FAN_OUT","fan_out","SELECT o.id, m.label FROM orders o JOIN (SELECT status, MIN(label) AS label FROM status_map GROUP BY status) m ON m.status=o.status","SELECT o.id, m.label FROM orders o JOIN status_map m ON m.status=o.status","status_map has several rows per status, per-status aggregation removed")
# positives: dropped filter
add("P09","DROPPED_PARTITION_FILTER","dropped_filter","SELECT customer_id, SUM(amount) r FROM orders WHERE order_date >= DATE '2025-01-01' GROUP BY customer_id","SELECT customer_id, SUM(amount) r FROM orders GROUP BY customer_id","date predicate removed")
add("P10","DROPPED_PARTITION_FILTER","dropped_filter","SELECT id FROM orders WHERE order_date >= DATE '2025-06-01'","SELECT id FROM orders WHERE order_date >= DATE '2020-01-01'","date predicate widened to cover all data")
add("P11","DROPPED_PARTITION_FILTER","dropped_filter","WITH recent AS (SELECT * FROM orders WHERE order_date >= DATE '2025-01-01') SELECT status, COUNT(*) n FROM recent GROUP BY status","WITH recent AS (SELECT * FROM orders) SELECT status, COUNT(*) n FROM recent GROUP BY status","filter lost when CTE was edited")
add("P12","DROPPED_PARTITION_FILTER","dropped_filter","SELECT o.id, c.name FROM orders o JOIN customers c ON c.id=o.customer_id WHERE o.order_date >= DATE '2025-01-01'","SELECT o.id, c.name FROM orders o LEFT JOIN customers c ON c.id=o.customer_id AND o.order_date >= DATE '2025-01-01'","filter moved into LEFT JOIN ON of the preserved table, no longer filters orders")
# negatives
add("N01","NONE","none","SELECT m.month, r.region FROM (VALUES (1),(2),(3),(4),(5),(6),(7),(8),(9),(10),(11),(12)) m(month) JOIN (SELECT DISTINCT region FROM customers) r ON TRUE","SELECT m.month, r.region FROM calendar_months m CROSS JOIN (SELECT DISTINCT region FROM customers) r","intentional small calendar x region spine (60 rows)")
add("N02","NONE","none","SELECT o.id FROM orders o WHERE o.order_date = (SELECT MAX(order_date) FROM orders)","SELECT o.id FROM orders o, (SELECT MAX(order_date) AS d FROM orders) m WHERE o.order_date = m.d","one-row scalar cross join (same as spec F01; see README on disagreement)")
add("N03","NONE","none","SELECT c.region, SUM(x.amount) s FROM customers c JOIN (SELECT customer_id, amount FROM orders WHERE status='a') x ON x.customer_id=c.id GROUP BY c.region","WITH x AS (SELECT customer_id, amount FROM orders WHERE status='a') SELECT c.region, SUM(x.amount) s FROM customers c JOIN x ON x.customer_id=c.id GROUP BY c.region","subquery to CTE")
add("N04","NONE","none",O,"SELECT o.id, o.amount, c.name FROM orders o, customers c WHERE c.id = o.customer_id","comma join with key in WHERE, same plan")
add("N05","NONE","none","SELECT o.id, o.amount FROM orders o","SELECT o.id, o.amount, c.region FROM orders o LEFT JOIN customers c ON c.id=o.customer_id","adds columns via unique-key dimension")
add("N06","NONE","none","SELECT o.customer_id, SUM(o.amount) s FROM orders o LEFT JOIN (SELECT DISTINCT customer_id FROM addresses) a ON a.customer_id=o.customer_id GROUP BY o.customer_id","SELECT o.customer_id, SUM(o.amount) s FROM orders o LEFT JOIN (SELECT customer_id FROM addresses GROUP BY customer_id) a ON a.customer_id=o.customer_id GROUP BY o.customer_id","dedup via GROUP BY instead of DISTINCT, join stays 1:1")
add("N07","NONE","none","SELECT o.customer_id, SUM(o.amount) s FROM orders o JOIN addresses a ON a.customer_id=o.customer_id GROUP BY o.customer_id","SELECT o.customer_id, SUM(o.amount) AS s FROM orders AS o INNER JOIN addresses AS a ON o.customer_id = a.customer_id GROUP BY 1","amplification already present in old, only formatting changed")
add("N08","NONE","none","SELECT customer_id, SUM(amount) r FROM orders WHERE order_date >= DATE '2025-01-01' GROUP BY customer_id","WITH f AS (SELECT * FROM orders WHERE order_date >= DATE '2025-01-01') SELECT customer_id, SUM(amount) r FROM f GROUP BY customer_id","filter moved into CTE")
add("N09","NONE","none","SELECT id FROM orders WHERE order_date >= DATE '2024-01-01'","SELECT id FROM orders WHERE order_date > DATE '2023-12-31'","equivalent boundary spelling")
add("N10","NONE","none","SELECT id FROM orders WHERE order_date >= DATE '2024-01-01'","SELECT id FROM orders WHERE order_date >= DATE '2025-01-01'","filter tightened, fewer rows read")
add("N11","NONE","none","SELECT id FROM orders WHERE order_date >= DATE '2024-01-01' AND order_date < DATE '2025-01-01'","SELECT id FROM orders WHERE order_date BETWEEN DATE '2024-01-01' AND DATE '2024-12-31'","BETWEEN rewrite of a range")
add("N12","NONE","none","SELECT m.month, COALESCE(SUM(o.amount),0) s FROM calendar_months m LEFT JOIN orders o ON month(o.order_date)=m.month GROUP BY m.month","SELECT m.month, COALESCE(SUM(o.amount),0) s FROM calendar_months m LEFT JOIN orders o ON m.month=month(o.order_date) GROUP BY m.month","calendar spine left join, no new flag")
for c in C:
    d=f"cases/{c['id']}"; os.makedirs(d,exist_ok=True)
    open(d+"/old.sql","w").write(c["old"]+"\n"); open(d+"/new.sql","w").write(c["new"]+"\n"); 
json.dump(C,open("manifest.json","w"),indent=1)
