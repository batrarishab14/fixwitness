select
    billing_id,
    account_id,
    billing_month,
    base_fee - credit_amount as net_fee
from {{ ref('stg') }}
