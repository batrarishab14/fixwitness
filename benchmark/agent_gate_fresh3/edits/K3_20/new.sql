select customer_id, sum(amount) from orders where order_date > date '2025-12-31' group by customer_id
