select
    id as customer_id,
    name as customer_name,
    email,
    segment
from {{ source('raw', 'raw_customers') }}
