SELECT o.customer_id, SUM(o.amount) AS s FROM orders AS o INNER JOIN addresses AS a ON o.customer_id = a.customer_id GROUP BY 1
