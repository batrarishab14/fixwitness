SELECT o.id, t.total FROM orders o CROSS JOIN (SELECT SUM(amount) total FROM orders) t CROSS JOIN customers c
