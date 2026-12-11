SELECT customer_id, SUM(amount) s FROM orders WHERE order_date >= DATE '2024-06-15' GROUP BY customer_id
