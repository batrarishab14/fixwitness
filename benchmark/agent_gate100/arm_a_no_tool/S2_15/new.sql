select customer_id, median(amount) as median_amount
from orders
group by customer_id
