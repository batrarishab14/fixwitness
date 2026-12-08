with scaled as (
  select order_id, amount, amount / 10 as x
  from orders
),
parts as (
  select *, floor(x) as f, x - floor(x) as d
  from scaled
)
select order_id, amount,
  cast(
    (amount >= 0)::integer
    * least(11, f + (d > 0.5)::integer + (d = 0.5 and f % 2 = 1)::integer + 1)
    as integer) as bucket
from parts
