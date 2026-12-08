select
  arg_max(order_id, order_date) as order_id,
  customer_id,
  arg_max(amount, order_date) as amount
from orders
group by customer_id
