select customer_id from orders where status = 'paid' union select customer_id from orders where status = 'refunded'
