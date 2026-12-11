SELECT customer_id, SUM(amount) r FROM orders WHERE order_date >= DATE '2025-01-01' GROUP BY customer_id
