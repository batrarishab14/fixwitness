select customer_id, count(*) as n from orders group by customer_id order by customer_id
