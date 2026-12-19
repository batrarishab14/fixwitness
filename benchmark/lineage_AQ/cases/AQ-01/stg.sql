select
    order_id,
    customer_id,
    order_date,
    status,
    amount_cents
from {{ source('raw', 'orders') }}
where deleted_at is null
