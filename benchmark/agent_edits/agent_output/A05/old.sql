select customer, sum(amount) as total, count(*) as n from orders where status <> 'cancelled' group by customer having sum(amount) > 100
