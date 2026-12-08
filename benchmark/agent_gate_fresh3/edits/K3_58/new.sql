select order_id, sum(amount) from payments where reversed is not true group by order_id
