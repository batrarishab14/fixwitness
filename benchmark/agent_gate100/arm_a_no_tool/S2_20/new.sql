select cast(date_trunc('month', order_date) as date) as month, count(*) as n, sum(amount) as total
from orders
where status <> 'cancelled'
group by 1
order by 1
