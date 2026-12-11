SELECT o.customer_id, SUM(o.amount) s FROM orders o LEFT JOIN (SELECT customer_id FROM addresses GROUP BY customer_id) a ON a.customer_id=o.customer_id GROUP BY o.customer_id
