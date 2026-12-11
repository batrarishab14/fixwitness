# Gemini-written, 11 Dec 2026, labels by reasoning only, no tool run, no tool output seen.
# Rebuilt by Claude from a paste that lost indentation, its '#' comment markers and the __main__ guard (mechanical fixes only).
# Case text, labels and reasons are Gemini's, unedited.
import json, os

S = "Gemini-written, 11 Dec 2026, labels by reasoning only, no tool run, no tool output seen."
C = []

def add(id, exp, flag, old, new, why, witness=None):
    entry = dict(
        id=id,
        expected_flag=exp,
        flag_class=flag,
        old=old,
        new=new,
        why=why,
        source=S,
        author="Gemini",
    )
    if witness is not None:
        entry["witness"] = witness
    C.append(entry)

# Positives: cartesian (cross product >= 10,000 rows from join with no join key between non-trivial inputs)
add(
    "G-P01", "CROSS_PRODUCT", "cartesian",
    "SELECT o.id, o.amount FROM orders o",
    "SELECT o.id, o.amount, a.city FROM orders o CROSS JOIN addresses a",
    "orders (3,000 rows) cross-joined with addresses (300 rows) has no join condition and emits 900,000 rows (>= 10,000).",
    "orders: 3,000 rows; addresses: 300 rows. OLD emits 3,000 rows; NEW emits 3,000 * 300 = 900,000 rows.",
)
add(
    "G-P02", "CROSS_PRODUCT", "cartesian",
    "SELECT o.id, i.item FROM orders o JOIN order_items i ON i.order_id = o.id",
    "SELECT o.id, i.item FROM orders o, order_items i",
    "comma join between orders (3,000 rows) and order_items (9,000 rows) has no join predicate and emits 27,000,000 rows (>= 10,000).",
    "orders: 3,000 rows; order_items: 9,000 rows. OLD emits 9,000 rows; NEW emits 3,000 * 9,000 = 27,000,000 rows.",
)
add(
    "G-P03", "CROSS_PRODUCT", "cartesian",
    "SELECT c.id, o.id AS order_id FROM customers c JOIN orders o ON o.customer_id = c.id",
    "SELECT c.id, o.id AS order_id FROM customers c JOIN orders o ON c.id >= 0 AND o.id >= 0",
    "join predicate only filters individual tables with no cross-table key between customers (100 rows) and orders (3,000 rows), emitting 300,000 rows (>= 10,000).",
    "customers: 100 rows; orders: 3,000 rows. OLD emits 3,000 rows; NEW emits 100 * 3,000 = 300,000 rows.",
)

# Positives: fan_out (> 2x larger input rows on a join in NEW not already present in OLD)
add(
    "G-P04", "FAN_OUT", "fan_out",
    "SELECT o.id, o.amount FROM orders o",
    "SELECT o.id, o.amount FROM orders o JOIN order_items i ON i.order_id = o.id",
    "each of the 3,000 orders matches 3 rows in order_items (9,000 rows), emitting 9,000 rows (3x the 3,000-row larger input, > 2x).",
    "orders: 3,000 rows (unique id); order_items: 9,000 rows (3 per order_id). OLD emits 3,000 rows; NEW emits 9,000 rows (3.0x > 2x).",
)
add(
    "G-P05", "FAN_OUT", "fan_out",
    "SELECT o.id, o.status FROM orders o",
    "SELECT o.id, o.status FROM orders o JOIN status_map m ON m.status = o.status",
    "each of the 3,000 orders matches 3 rows in status_map (3 per status), emitting 9,000 rows (3x the 3,000-row larger input, > 2x).",
    "orders: 3,000 rows; status_map: 9 rows (3 per status). OLD emits 3,000 rows; NEW emits 9,000 rows (3.0x > 2x).",
)
add(
    "G-P06", "FAN_OUT", "fan_out",
    "SELECT a.customer_id, a.city FROM addresses a",
    "SELECT a.customer_id, a.city FROM addresses a JOIN orders o ON o.customer_id = a.customer_id",
    "each of the 300 addresses matches 30 orders (3,000 orders / 100 customers), emitting 9,000 rows (30x the 3,000-row larger input, > 2x).",
    "addresses: 300 rows (3 per customer_id); orders: 3,000 rows (30 per customer_id). OLD emits 300 rows; NEW emits 9,000 rows (30.0x > 2x).",
)

# Positives: dropped_filter (orders scan filter removed or widened so orders rows read > 2x)
add(
    "G-P07", "DROPPED_PARTITION_FILTER", "dropped_filter",
    "SELECT id, amount FROM orders WHERE order_date >= DATE '2025-10-01'",
    "SELECT id, amount FROM orders",
    "removing the order_date filter on orders (3,000 rows across 1,095 days from 2023-01-01) increases scanned rows from ~274 to 3,000 (> 2x).",
    "orders spans 2023-01-01 to 2025-12-30 (1,095 days, 3,000 rows). OLD filters >= 2025-10-01 (~274 rows); NEW scans all 3,000 rows (> 2x).",
)
add(
    "G-P08", "DROPPED_PARTITION_FILTER", "dropped_filter",
    "SELECT customer_id, SUM(amount) s FROM orders WHERE order_date = DATE '2024-06-15' GROUP BY customer_id",
    "SELECT customer_id, SUM(amount) s FROM orders WHERE order_date >= DATE '2024-06-15' GROUP BY customer_id",
    "widening equality order_date = DATE '2024-06-15' (~3 rows) to >= DATE '2024-06-15' (~1,500 rows) increases orders rows read by > 2x.",
    "orders has 3,000 rows over 1,095 days. OLD matches ~3 rows on 2024-06-15; NEW matches ~1,500 rows (> 2x).",
)
add(
    "G-P09", "DROPPED_PARTITION_FILTER", "dropped_filter",
    "WITH recent AS (SELECT id, amount FROM orders WHERE order_date >= DATE '2025-07-01') SELECT SUM(amount) FROM recent",
    "WITH recent AS (SELECT id, amount FROM orders WHERE order_date >= DATE '2024-01-01') SELECT SUM(amount) FROM recent",
    "widening the orders date threshold from 2025-07-01 (~500 rows) to 2024-01-01 (~2,000 rows) increases rows read from orders by ~4x (> 2x).",
    "orders spans 2023-01-01 to 2025-12-30. OLD reads ~500 rows (>= 2025-07-01); NEW reads ~2,000 rows (>= 2024-01-01, ~4x > 2x).",
)

# Negatives: NONE
add(
    "G-N01", "NONE", "none",
    "SELECT m.month FROM calendar_months m",
    "SELECT m.month, cm.month AS next_m FROM calendar_months m CROSS JOIN calendar_months cm",
    "small 12 x 12 calendar_months cross join emits only 144 rows (< 10,000) and no fan-out or dropped orders filter.",
)
add(
    "G-N02", "NONE", "none",
    "SELECT id, amount FROM orders WHERE order_date >= DATE '2025-01-01'",
    "SELECT id, amount FROM (SELECT * FROM orders WHERE order_date >= DATE '2025-01-01') sub",
    "wrapping the filtered orders scan in a subquery preserves the exact same orders filter and row count.",
)
add(
    "G-N03", "NONE", "none",
    "SELECT o.id, o.amount FROM orders o",
    "SELECT o.id, o.amount, c.name FROM orders o LEFT JOIN customers c ON c.id = o.customer_id",
    "joining orders (3,000 rows) to unique customers.id (100 rows) emits 3,000 rows (1.0x, not > 2x) and no cross product or dropped filter.",
)
add(
    "G-N04", "NONE", "none",
    "SELECT o.id, o.amount FROM orders o JOIN order_items i ON i.order_id = o.id",
    "SELECT o.id, o.amount FROM orders o INNER JOIN order_items i ON o.id = i.order_id",
    "the 3x order_items fan-out was already present in OLD, so no new fan-out, cross product, or dropped filter is introduced.",
)
add(
    "G-N05", "NONE", "none",
    "SELECT id, amount FROM orders WHERE order_date >= DATE '2025-01-01' AND order_date <= DATE '2025-03-31'",
    "SELECT id, amount FROM orders WHERE order_date >= DATE '2025-02-01' AND order_date <= DATE '2025-02-28'",
    "tightening the orders date range from Q1 2025 to February 2025 reads fewer orders rows, not more.",
)
add(
    "G-N06", "NONE", "none",
    "SELECT o.id, (SELECT MAX(order_date) FROM orders) AS max_d FROM orders o",
    "SELECT o.id, m.max_d FROM orders o CROSS JOIN (SELECT MAX(order_date) AS max_d FROM orders) m",
    "a 1-row scalar subquery cross-joined to 3,000 orders emits 3,000 rows (< 10,000) and is a scalar cross join, not a cartesian flag.",
)

if __name__ == "__main__":
    os.makedirs("cases", exist_ok=True)
    for c in C:
        d = f"cases/{c['id']}"
        os.makedirs(d, exist_ok=True)
        with open(d + "/old.sql", "w") as f:
            f.write(c["old"] + "\n")
        with open(d + "/new.sql", "w") as f:
            f.write(c["new"] + "\n")
    with open("manifest.json", "w") as f:
        json.dump(C, f, indent=1)
