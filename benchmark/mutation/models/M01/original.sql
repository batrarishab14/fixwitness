-- title: jaffle-shop style customer summary (customers, orders, payments)
-- Written from scratch for this benchmark; the structure (staging CTEs -> customer mart)
-- follows the public jaffle_shop idea (dbt-labs/jaffle_shop, Apache-2.0), no code copied.
with valid_orders as (
    select order_id, customer_id, order_date
    from orders
    where lower(coalesce(status, '')) not in ('returned', 'return_pending')
),
order_payments as (
    select order_id, sum(amount_cents) / 100.0 as amount
    from payments
    group by order_id
)
select
    c.customer_id,
    lower(c.first_name) as first_name,
    min(o.order_date) as first_order,
    max(o.order_date) as most_recent_order,
    count(o.order_id) as number_of_orders,
    coalesce(sum(p.amount), 0) as lifetime_value
from customers c
left join valid_orders o on o.customer_id = c.customer_id
left join order_payments p on p.order_id = o.order_id
group by c.customer_id, lower(c.first_name)
