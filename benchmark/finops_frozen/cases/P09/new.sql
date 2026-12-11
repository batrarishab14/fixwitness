SELECT customer_id, SUM(amount) r FROM orders GROUP BY customer_id
