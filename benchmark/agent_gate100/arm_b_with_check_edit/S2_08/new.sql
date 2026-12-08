select (m).o as order_id, customer_id, (m).a as amount
from (
  select customer_id, arg_max(struct_pack(o := order_id, a := amount), coalesce(order_date, '-infinity'::date)) as m
  from orders
  group by customer_id
)
