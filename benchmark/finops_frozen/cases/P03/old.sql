SELECT o.id, SUM(o.amount) OVER () AS total FROM orders o
