SELECT o.id, o.amount FROM orders o INNER JOIN order_items i ON o.id = i.order_id
