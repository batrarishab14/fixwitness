with orders as (
    select id as order_id, customer as customer_id, date_trunc('day', ordered_at) as ordered_at,
           round(order_total / 100.0, 2) as order_total
    from raw_orders
),
first_orders as (
    select customer_id, min(ordered_at) as first_ordered_at
    from orders
    group by customer_id
)
select orders.order_id, orders.customer_id, orders.ordered_at, orders.order_total
from orders
join first_orders
  on orders.customer_id = first_orders.customer_id
 and orders.ordered_at = first_orders.first_ordered_at
