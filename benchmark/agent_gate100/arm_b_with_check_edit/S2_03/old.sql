select customer_id, order_date, count(*) as n_records
from orders
group by customer_id, order_date
having count(*) > 1
