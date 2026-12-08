select order_id, amount,
  least(11, floor(amount / 10 + 0.5)::integer + 1) * cast(amount >= 0 as integer) as bucket
from orders
