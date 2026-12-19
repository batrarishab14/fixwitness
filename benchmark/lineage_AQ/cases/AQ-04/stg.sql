select
    invoice_id,
    account_id,
    invoice_month,
    gross_amount,
    coalesce(discount_amount, 0) as discount_amount
from {{ source('raw', 'invoices') }}
where status = 'paid'
