select o.id, (select c.region from customers c where c.customer = o.customer limit 1) as region from orders o
