select
    c.customer_id,
    c.email,
    count(i.invoice_id) as open_invoices
from customer c
left join invoice i
    on i.customer_id = c.customer_id
    and i.status = 'open'
where c.customer_id not in (
    select s.customer_id
    from subscription s
    where s.status = 'canceled'
)
group by c.customer_id, c.email
order by c.customer_id;
