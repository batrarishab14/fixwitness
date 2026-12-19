select
    lead_id,
    email_domain,
    channel,
    created_date
from {{ source('raw', 'leads') }}
where is_bot = false
