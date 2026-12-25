SELECT o.customer_id, COUNT(DISTINCT o.id) AS n FROM orders o LEFT JOIN addresses a ON a.customer_id = o.customer_id GROUP BY o.customer_id
