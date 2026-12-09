select order_id, min(paid_on) as last_paid from payments group by order_id
