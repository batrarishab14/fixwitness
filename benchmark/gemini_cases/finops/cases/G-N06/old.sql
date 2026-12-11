SELECT o.id, (SELECT MAX(order_date) FROM orders) AS max_d FROM orders o
