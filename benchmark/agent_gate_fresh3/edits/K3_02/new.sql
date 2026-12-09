select c.region, sum(o.amount) as total from customers c left join orders o on c.customer_id = o.customer_id and o.status = 'paid' group by c.region
