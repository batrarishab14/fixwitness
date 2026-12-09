select c.region, sum(o.amount) as total from orders o join customers c on c.customer_id = o.customer_id where o.status = 'paid' group by c.region
