select
    i.invoice_id,
    i.number as invoice_number,
    i.status,
    coalesce(i.amount_due, 0) as amount_due,
    coalesce(i.amount_paid, 0) as amount_paid,
    (
        select count(distinct li.unique_invoice_line_item_id)
        from invoice_line_item li
        where li.invoice_id = i.invoice_id
        group by li.invoice_id
    ) as number_of_line_items,
    (
        select coalesce(sum(li.quantity), 0)
        from invoice_line_item li
        where li.invoice_id = i.invoice_id
        group by li.invoice_id
    ) as total_quantity,
    ch.amount as charge_amount,
    ch.status as charge_status,
    c.customer_id,
    c.email as customer_email,
    c.is_delinquent as customer_is_delinquent
from invoice i
left join charge ch on i.charge_id = ch.charge_id and i.invoice_id = ch.invoice_id
left join customer c on i.customer_id = c.customer_id
order by i.invoice_id;
