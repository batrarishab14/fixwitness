select o.customer_id as id
from orders as o
where o.customer_id is not null
  and o.status <> 'cancelled'
  and not exists (
    select 1 from customers as c
    where c.customer_id = o.customer_id and c.country is not null
  )
