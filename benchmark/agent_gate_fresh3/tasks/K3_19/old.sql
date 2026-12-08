select c.customer_id, count(o.order_id) as n from customers c left join orders o on c.customer_id = o.customer_id group by c.customer_id
