select o.* from orders o
where o.order_date = (select max(o2.order_date) from orders o2 where o2.customer_id = o.customer_id)
