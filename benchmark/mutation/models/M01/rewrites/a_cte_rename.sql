-- rewrite: CTEs renamed and reordered, aggregation moved into a CTE
with pay as (
    select order_id, sum(amount_cents) / 100.0 as order_total
    from payments
    group by order_id
),
kept as (
    select order_id, customer_id, order_date
    from orders
    where lower(coalesce(status, '')) not in ('returned', 'return_pending')
),
per_customer as (
    select k.customer_id,
           min(k.order_date) as first_order,
           max(k.order_date) as most_recent_order,
           count(k.order_id) as number_of_orders,
           sum(pay.order_total) as lifetime_value
    from kept k
    left join pay on pay.order_id = k.order_id
    group by k.customer_id
)
select cu.customer_id,
       lower(cu.first_name) as first_name,
       pc.first_order,
       pc.most_recent_order,
       coalesce(pc.number_of_orders, 0) as number_of_orders,
       coalesce(pc.lifetime_value, 0) as lifetime_value
from per_customer pc
right join customers cu on cu.customer_id = pc.customer_id
