select c.customer_id, c.name
from customers c
where not exists (select 1 from orders o where o.customer_id is null or o.customer_id = c.customer_id)
  and (c.customer_id is not null or not exists (select 1 from orders))
