select *
from orders
qualify customer_id is not null and order_date = max(order_date) over (partition by customer_id)
