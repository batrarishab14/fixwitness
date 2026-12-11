SELECT id, amount FROM (SELECT * FROM orders WHERE order_date >= DATE '2025-01-01') sub
