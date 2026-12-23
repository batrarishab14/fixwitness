select
    id as order_id,
    customer_id,
    status,
    amount,
    {{ dbt.date_trunc('day', 'ordered_at') }} as ordered_at
from {{ source('raw', 'raw_orders') }}
