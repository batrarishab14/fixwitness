select order_id, count(*) from payments group by order_id having count(*) > 1
