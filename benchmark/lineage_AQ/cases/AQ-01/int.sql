select
    order_id,
    customer_id,
    order_date,
    amount_cents / 100.0 as order_amount
from {{ ref('stg') }}
where status = 'completed'
