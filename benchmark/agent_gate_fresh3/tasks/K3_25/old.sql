select count(*) from orders o where exists (select 1 from customers c where c.customer_id = o.customer_id)
