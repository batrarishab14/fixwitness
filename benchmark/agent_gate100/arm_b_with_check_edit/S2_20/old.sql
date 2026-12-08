select cast(strftime(order_date, '%Y-%m-01') as date) as month, count(*) as n, sum(amount) as total
from orders
where status <> 'cancelled'
group by 1
order by 1
