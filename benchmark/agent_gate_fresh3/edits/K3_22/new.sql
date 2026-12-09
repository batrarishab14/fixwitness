select o.order_id, c.region from customers c join orders o on o.customer_id = c.customer_id
