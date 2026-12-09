select p.order_id, p.amount from payments p where p.paid_on is null or p.paid_on > date '2026-01-01'
