select
    c.customer_id,
    c.email,
    count(i.invoice_id) as open_invoices
from customer c
left join invoice i
    on i.customer_id = c.customer_id
    and i.status = 'open'
where not exists (
    select 1
    from subscription s
    where s.status = 'canceled'
      and s.customer_id = c.customer_id
)
-- NOT IN semantics: a NULL on either side of the comparison makes it non-TRUE
and not exists (
    select 1
    from subscription s
    where s.status = 'canceled'
      and (s.customer_id is null or c.customer_id is null)
)
group by c.customer_id, c.email
order by c.customer_id;
