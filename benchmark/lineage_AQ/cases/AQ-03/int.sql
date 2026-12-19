select
    store_id,
    order_date,
    count(distinct order_id) as order_count,
    sum(net_price) as daily_revenue
from {{ ref('stg') }}
group by store_id, order_date
