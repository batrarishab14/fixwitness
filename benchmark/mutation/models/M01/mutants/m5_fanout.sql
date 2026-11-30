-- mistake: payments joined without pre-aggregation: an order with 2 payments is counted twice
with valid_orders as (
    select order_id, customer_id, order_date
    from orders
    where lower(coalesce(status, '')) not in ('returned', 'return_pending')
)
select
    c.customer_id,
    lower(c.first_name) as first_name,
    min(o.order_date) as first_order,
    max(o.order_date) as most_recent_order,
    count(o.order_id) as number_of_orders,
    coalesce(sum(p.amount_cents / 100.0), 0) as lifetime_value
from customers c
left join valid_orders o on o.customer_id = c.customer_id
left join payments p on p.order_id = o.order_id
group by c.customer_id, lower(c.first_name)
