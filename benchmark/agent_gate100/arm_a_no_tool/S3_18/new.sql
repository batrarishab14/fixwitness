select count(distinct customer_id) as buyers
from orders
where status = 'paid'
