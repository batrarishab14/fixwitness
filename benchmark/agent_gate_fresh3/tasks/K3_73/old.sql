select order_id, sum(amount) from payments group by order_id
