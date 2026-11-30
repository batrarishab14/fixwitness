-- rewrite: anti-join written as LEFT JOIN ... IS NULL on a de-duplicated returns CTE
with returned as (select distinct order_id from returns where order_id is not null)
select o.customer_id, count(*) as kept_orders, sum(o.amount) as kept_revenue
from orders o
left join returned r on r.order_id = o.order_id
where r.order_id is null and lower(o.status) = 'paid'
group by o.customer_id
