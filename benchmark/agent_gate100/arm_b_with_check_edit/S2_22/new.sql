select order_id, customer_id, amount
from orders
qualify row_number() over (partition by customer_id order by amount desc) <= 3
