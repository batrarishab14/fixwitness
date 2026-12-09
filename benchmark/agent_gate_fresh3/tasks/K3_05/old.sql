select customer_id, coalesce(sum(amount), 0) as total from orders group by customer_id
