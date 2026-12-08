select
    c.customer_id,
    c.email,
    (select count(*) from invoice i where i.customer_id = c.customer_id) as invoice_count,
    (select coalesce(sum(i.amount_paid), 0) from invoice i where i.customer_id = c.customer_id and i.status = 'paid') as paid_total,
    (select max(i.amount_paid) from invoice i where i.customer_id = c.customer_id) as largest_invoice
from customer c
order by c.customer_id;
