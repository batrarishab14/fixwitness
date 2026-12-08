select distinct
    customer_id,
    order_date,
    count(*) over (partition by customer_id, order_date) as n_records
from orders
qualify count(*) over (partition by customer_id, order_date) > 1
