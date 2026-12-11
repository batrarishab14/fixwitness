SELECT c.region, SUM(o.amount) s FROM orders o JOIN customers c ON c.id=o.customer_id GROUP BY c.region
