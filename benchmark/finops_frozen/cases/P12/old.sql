SELECT o.id, c.name FROM orders o JOIN customers c ON c.id=o.customer_id WHERE o.order_date >= DATE '2025-01-01'
