select
    i.invoice_id,
    i.customer_id,
    i.invoice_amount,
    coalesce(t.tier, 'standard') as tier,
    coalesce(d.discount_pct, 0) as discount_pct,
    i.invoice_amount * (1 - coalesce(d.discount_pct, 0) / 100) as net_amount
from invoices i
left join customer_tiers t
    on t.customer_id = i.customer_id
left join discounts d
    on d.customer_id = i.customer_id
order by i.invoice_id
