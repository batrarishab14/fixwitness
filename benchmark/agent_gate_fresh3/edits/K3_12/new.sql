select o.customer_id, max(o.order_date) as last_order from orders as o group by o.customer_id
