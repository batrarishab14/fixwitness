select
    ticket_id,
    customer_tier,
    created_date,
    resolved_date
from {{ source('raw', 'tickets') }}
where channel <> 'spam'
