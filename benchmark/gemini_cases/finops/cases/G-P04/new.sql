SELECT o.id, o.amount FROM orders o JOIN order_items i ON i.order_id = o.id
