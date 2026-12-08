select distinct o.customer_id
from orders o
join customers c
  on c.customer_id is not distinct from o.customer_id
where o.status = 'completed' and c.country = 'US'
