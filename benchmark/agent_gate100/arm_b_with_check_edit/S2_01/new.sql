select *, row_number() over (partition by customer_id order by order_date desc) as rn
from orders
qualify row_number() over (partition by customer_id order by order_date desc) = 1
