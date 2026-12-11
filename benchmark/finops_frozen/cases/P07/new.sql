SELECT DISTINCT o1.customer_id FROM orders o1 JOIN orders o2 ON o2.customer_id=o1.customer_id WHERE o1.amount > 40
