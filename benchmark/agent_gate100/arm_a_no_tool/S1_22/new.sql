select
    o.order_id,
    o.customer_id,
    o.order_date,
    coalesce(sum(p.amount), 0) as total_amount,
    coalesce(sum(p.amount) filter (where p.payment_method = 'bank_transfer'), 0) as bank_transfer_amount,
    coalesce(sum(p.amount) filter (where p.payment_method = 'credit_card'), 0) as credit_card_amount
from stg_orders as o
left join stg_payments as p
    on o.order_id = p.order_id
   and p.status = 'success'
group by o.order_id, o.customer_id, o.order_date
