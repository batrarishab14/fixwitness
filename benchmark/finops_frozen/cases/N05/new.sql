SELECT o.id, o.amount, c.region FROM orders o LEFT JOIN customers c ON c.id=o.customer_id
