select order_id, count(*) from payments group by order_id having count(distinct pay_id) > 1
