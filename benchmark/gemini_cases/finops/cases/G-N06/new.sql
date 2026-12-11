SELECT o.id, m.max_d FROM orders o CROSS JOIN (SELECT MAX(order_date) AS max_d FROM orders) m
