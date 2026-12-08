select o.id, o.amount
from orders o
where not exists (
  select 1 from blocked b
  where b.customer = o.customer or b.customer is null or o.customer is null)
