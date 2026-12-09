select count(*) from orders o where o.customer_id not in (select customer_id from customers)
