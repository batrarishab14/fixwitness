select p.order_id, p.amount from payments p where not (p.paid_on is null)
