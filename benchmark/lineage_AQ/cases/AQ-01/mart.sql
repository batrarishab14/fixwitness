select
    customer_id,
    count(order_id) as completed_orders,
    sum(order_amount) as lifetime_revenue
from {{ ref('int') }}
group by customer_id
