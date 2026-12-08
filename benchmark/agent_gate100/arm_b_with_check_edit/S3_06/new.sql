select id, paid_on, amount,
  case when paid_on is null then null
       else sum(amount) over (order by paid_on range between unbounded preceding and current row) end as running_total
from payments
order by paid_on, id
