select customer_id from orders where status = 'paid' union all select customer_id from orders where status = 'refunded'
