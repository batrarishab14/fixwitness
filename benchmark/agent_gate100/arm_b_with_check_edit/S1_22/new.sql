select
    o.order_id,
    o.customer_id,
    o.order_date,
    coalesce(sum(p.amount), 0) as total_amount,
    coalesce(sum(case when p.payment_method = 'bank_transfer' then p.amount else 0 end), 0) as bank_transfer_amount,
    coalesce(sum(case when p.payment_method = 'credit_card' then p.amount else 0 end), 0) as credit_card_amount
from (select *, row_number() over () as row_id from stg_orders) as o
left join stg_payments as p
    on o.order_id = p.order_id and p.status = 'success'
group by o.row_id, o.order_id, o.customer_id, o.order_date
