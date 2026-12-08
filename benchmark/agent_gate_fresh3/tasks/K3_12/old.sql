select customer_id, max(order_date) as last_order from orders group by customer_id
