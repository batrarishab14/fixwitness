select customer_id, quantile_cont(amount, 0.5) as median_amount
from orders
group by customer_id
