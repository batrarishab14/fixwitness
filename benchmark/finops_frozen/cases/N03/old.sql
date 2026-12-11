SELECT c.region, SUM(x.amount) s FROM customers c JOIN (SELECT customer_id, amount FROM orders WHERE status='a') x ON x.customer_id=c.id GROUP BY c.region
