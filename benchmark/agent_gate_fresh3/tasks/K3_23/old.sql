select o.order_id, c.region from orders o join customers c on o.customer_id = c.customer_id
