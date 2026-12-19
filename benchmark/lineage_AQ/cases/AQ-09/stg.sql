select
    sale_id,
    region,
    sale_date,
    amount_usd
from {{ source('raw', 'sales') }}
where is_valid = true
