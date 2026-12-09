select customer_id, sum(coalesce(amount, 0)) as total from orders group by customer_id
