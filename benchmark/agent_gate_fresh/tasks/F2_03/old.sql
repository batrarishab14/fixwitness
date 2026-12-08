with invoice_line_item_agg as (
    select
        invoice_id,
        coalesce(count(distinct unique_invoice_line_item_id), 0) as number_of_line_items,
        coalesce(sum(quantity), 0) as total_quantity
    from invoice_line_item
    group by 1
)
select
    i.invoice_id,
    i.number as invoice_number,
    i.status,
    coalesce(i.amount_due, 0) as amount_due,
    coalesce(i.amount_paid, 0) as amount_paid,
    ili.number_of_line_items,
    ili.total_quantity,
    ch.amount as charge_amount,
    ch.status as charge_status,
    c.customer_id,
    c.email as customer_email,
    c.is_delinquent as customer_is_delinquent
from invoice i
left join invoice_line_item_agg ili on i.invoice_id = ili.invoice_id
left join charge ch on i.charge_id = ch.charge_id and i.invoice_id = ch.invoice_id
left join customer c on i.customer_id = c.customer_id
order by i.invoice_id;
