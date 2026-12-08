select
    customer_id,
    order_id,
    order_ts,
    amount,
    date_diff('day', lag(order_ts) over (partition by customer_id order by order_ts, order_id), order_ts) as days_since_prev,
    lead(amount) over (partition by customer_id order by order_ts, order_id) as next_amount,
    amount - lag(amount) over (partition by customer_id order by order_ts, order_id) as amount_change
from orders
order by customer_id, order_ts, order_id
