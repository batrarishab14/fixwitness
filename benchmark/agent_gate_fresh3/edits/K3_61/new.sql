select p.order_id, max(p.paid_on) as last_paid from payments p group by p.order_id
