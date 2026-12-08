select o.order_id, c.region from orders o inner join customers c on c.customer_id = o.customer_id where c.region = 'EU'
