select count(*) from orders o where o.customer_id in (select customer_id from customers)
