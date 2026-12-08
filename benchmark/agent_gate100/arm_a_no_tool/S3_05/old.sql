select o.* from orders o left join orders o2
 on o.customer_id = o2.customer_id and (o.order_date < o2.order_date or (o.order_date = o2.order_date and o.id < o2.id))
where o2.id is null
