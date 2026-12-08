select order_id, sum(amount) as paid from payments group by order_id
