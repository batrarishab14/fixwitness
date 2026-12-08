select order_id, customer_id, amount
from orders
qualify row_number() over (partition by customer_id order by order_date desc) = 1
