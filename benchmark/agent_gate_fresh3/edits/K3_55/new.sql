select order_id, count(*) from payments group by 1 having count(*) > 1
