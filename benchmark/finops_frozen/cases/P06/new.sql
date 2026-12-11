SELECT o.status, COUNT(DISTINCT o.id) n FROM orders o JOIN order_items i ON i.order_id=o.id GROUP BY o.status
