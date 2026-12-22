select
  customer_id,
  sum(amount - coalesce(discount, 0)) as revenue
from {{ ref('orders') }}
where status = 'shipped'
group by customer_id
