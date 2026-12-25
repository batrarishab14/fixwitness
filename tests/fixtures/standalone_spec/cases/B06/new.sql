SELECT customer_id, SUM(DISTINCT amount) AS total FROM orders GROUP BY customer_id
