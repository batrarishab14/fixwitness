select o.*
from orders o
left join orders later
  on later.customer_id = o.customer_id
 and (later.order_date > o.order_date or (later.order_date = o.order_date and later.id > o.id))
where later.id is null
