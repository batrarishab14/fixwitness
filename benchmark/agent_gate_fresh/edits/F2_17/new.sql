with invoice_agg as (
    select
        customer_id,
        count(*) as invoice_count,
        coalesce(sum(amount_paid) filter (where status = 'paid'), 0) as paid_total,
        max(amount_paid) as largest_invoice
    from invoice
    group by customer_id
)
select
    c.customer_id,
    c.email,
    coalesce(agg.invoice_count, 0) as invoice_count,
    coalesce(agg.paid_total, 0) as paid_total,
    agg.largest_invoice
from customer c
left join invoice_agg agg on agg.customer_id = c.customer_id
order by c.customer_id;
