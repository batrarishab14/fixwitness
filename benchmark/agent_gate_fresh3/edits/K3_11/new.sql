select c.customer_id, o.order_id from customers c left join orders o on c.customer_id = o.customer_id where o.status = 'paid' or o.status is null
