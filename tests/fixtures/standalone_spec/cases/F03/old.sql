SELECT customer_id, SUM(amount) AS revenue FROM orders WHERE order_date >= DATE '2024-01-01' GROUP BY customer_id
