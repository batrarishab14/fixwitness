SELECT customer_id, COUNT(status) AS n FROM orders GROUP BY customer_id
