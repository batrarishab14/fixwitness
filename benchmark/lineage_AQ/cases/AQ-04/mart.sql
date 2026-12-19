select
    invoice_month,
    count(invoice_id) as paid_invoices,
    sum(net_amount) as net_revenue
from {{ ref('int') }}
group by invoice_month
