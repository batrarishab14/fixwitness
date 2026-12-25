SELECT o.id FROM orders o, (SELECT MAX(order_date) AS d FROM orders) m WHERE o.order_date = m.d
