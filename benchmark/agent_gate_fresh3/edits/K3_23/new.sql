select o.order_id, c.region from orders o join customers c on o.order_id = c.customer_id
