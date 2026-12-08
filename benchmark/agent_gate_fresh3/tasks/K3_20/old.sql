select customer_id, sum(amount) from orders where order_date >= date '2026-01-01' group by customer_id
