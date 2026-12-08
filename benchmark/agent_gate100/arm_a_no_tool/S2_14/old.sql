select order_id, amount,
  case when amount < 0 then 0
       when amount >= 100 then 11
       else cast(amount / 10 as integer) + 1 end as bucket
from orders
