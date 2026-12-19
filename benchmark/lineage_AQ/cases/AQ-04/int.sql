select
    invoice_id,
    account_id,
    invoice_month,
    gross_amount - discount_amount as net_amount
from {{ ref('stg') }}
