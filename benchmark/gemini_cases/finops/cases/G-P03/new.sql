SELECT c.id, o.id AS order_id FROM customers c JOIN orders o ON c.id >= 0 AND o.id >= 0
