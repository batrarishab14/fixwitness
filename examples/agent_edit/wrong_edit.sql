select o.id, o.amount
from orders o
where o.customer is not null
  and not exists (select 1 from blocked b where b.customer = o.customer)
  and not exists (select 1 from blocked b where b.customer is null)
