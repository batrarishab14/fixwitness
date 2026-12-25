SELECT o.id FROM orders o WHERE o.order_date = (SELECT MAX(order_date) FROM orders)
