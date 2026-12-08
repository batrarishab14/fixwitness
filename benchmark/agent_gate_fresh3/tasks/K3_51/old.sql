select order_id, sum(amount) as paid from payments where not reversed group by order_id
