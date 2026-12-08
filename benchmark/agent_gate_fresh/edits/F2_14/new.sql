select distinct c.customer_id, c.email
from customer c
where not exists (
    select 1
    from subscription s
    where s.customer_id = c.customer_id
      and s.status = 'active'
)
order by c.customer_id;
