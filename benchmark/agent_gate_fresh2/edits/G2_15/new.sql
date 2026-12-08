select
    customer_id,
    order_id,
    order_ts,
    amount,
    date_diff('day', lag(order_ts) over w, order_ts) as days_since_prev,
    lead(amount) over w as next_amount,
    amount - lag(amount) over w as amount_change
from orders
window w as (partition by customer_id order by order_ts, order_id)
order by customer_id, order_ts, order_id
