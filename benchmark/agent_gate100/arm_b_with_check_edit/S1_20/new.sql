with orders as (
    select id as order_id, customer as customer_id, date_trunc('day', ordered_at) as ordered_at,
           round(order_total / 100.0, 2) as order_total
    from raw_orders
),
ranked as (
    select order_id, customer_id, ordered_at, order_total,
           min(ordered_at) over (partition by customer_id) as first_ordered_at
    from orders
)
select order_id, customer_id, ordered_at, order_total
from ranked
where customer_id is not null and ordered_at = first_ordered_at
