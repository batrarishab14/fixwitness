SELECT customer_id, SUM(amount) s FROM orders GROUP BY customer_id
