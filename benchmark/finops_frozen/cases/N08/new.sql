WITH f AS (SELECT * FROM orders WHERE order_date >= DATE '2025-01-01') SELECT customer_id, SUM(amount) r FROM f GROUP BY customer_id
