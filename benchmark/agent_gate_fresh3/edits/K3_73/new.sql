select p.order_id, sum(p.amount) as total_amount from payments p group by p.order_id
