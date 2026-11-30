-- rewrite: NOT IN made NULL-safe by filtering the subquery
select customer_id, count(*) as kept_orders, sum(amount) as kept_revenue
from orders
where order_id not in (select order_id from returns where order_id is not null)
  and lower(status) = 'paid'
group by customer_id
