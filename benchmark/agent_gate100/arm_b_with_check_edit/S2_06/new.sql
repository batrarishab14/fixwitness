select
  customer_id,
  coalesce(sum(amount) filter (where status = 'completed'), 0) as completed,
  coalesce(sum(amount) filter (where status = 'returned'), 0) as returned,
  coalesce(sum(amount) filter (where status = 'placed'), 0) as placed
from orders
group by customer_id
