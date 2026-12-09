select c.region, sum(o.amount) as revenue from orders o inner join customers c on c.customer_id = o.customer_id where o.status = 'paid' group by c.region
