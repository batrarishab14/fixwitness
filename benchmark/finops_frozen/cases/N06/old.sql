SELECT o.customer_id, SUM(o.amount) s FROM orders o LEFT JOIN (SELECT DISTINCT customer_id FROM addresses) a ON a.customer_id=o.customer_id GROUP BY o.customer_id
