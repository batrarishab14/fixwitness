-- title: paid orders that were never returned, per customer (anti-join with NOT EXISTS)
select
    o.customer_id,
    count(*) as kept_orders,
    sum(o.amount) as kept_revenue
from orders o
where lower(o.status) = 'paid'
  and not exists (select 1 from returns r where r.order_id = o.order_id)
group by o.customer_id
