SELECT customer_id, COUNT(*) AS n FROM (SELECT * FROM orders WHERE amount > 100) AS big GROUP BY customer_id
