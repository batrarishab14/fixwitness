SELECT o.id, c.name FROM orders o LEFT JOIN customers c ON c.id=o.customer_id AND o.order_date >= DATE '2025-01-01'
