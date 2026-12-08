select
  customer_id,
  sum(case when status = 'completed' then amount else 0 end) as completed,
  sum(case when status = 'returned' then amount else 0 end) as returned,
  sum(case when status = 'placed' then amount else 0 end) as placed
from orders
group by customer_id
