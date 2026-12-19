select
    store_id,
    sum(order_count) as total_orders,
    sum(daily_revenue) as total_revenue,
    round(sum(daily_revenue) * 1.0 / nullif(sum(order_count), 0), 2) as avg_order_value
from {{ ref('int') }}
group by store_id
