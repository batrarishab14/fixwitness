select max(order_date) as most_recent,
       current_date - interval 7 day as cutoff
from orders
having max(order_date) < current_date - interval 7 day
