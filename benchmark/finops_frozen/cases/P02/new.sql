SELECT c.region, SUM(o.amount) s FROM orders o JOIN customers c ON 1=1 GROUP BY c.region
