SELECT customer_id, COUNT(DISTINCT id) AS n FROM orders GROUP BY customer_id
