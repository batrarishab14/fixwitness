select c.customer_id, o.order_id from customers c inner join orders o on c.customer_id = o.customer_id and o.status = 'paid'
