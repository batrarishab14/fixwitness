select
    billing_id,
    account_id,
    billing_month,
    base_fee,
    coalesce(credit_amount, 0) as credit_amount
from {{ source('raw', 'billings') }}
where billing_status = 'finalized'
