select order_id, max(paid_on) as last_paid from payments group by order_id
