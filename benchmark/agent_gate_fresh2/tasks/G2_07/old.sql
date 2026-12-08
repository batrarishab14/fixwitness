select
    cast(date_trunc('month', o.order_date) as date) as order_month,
    count(distinct o.order_id) as orders_count,
    count(distinct ol.sku) as skus_sold,
    count(ol.line_id) as line_count,
    count(distinct p.payment_id) as payment_count,
    sum(p.amount) as paid_amount
from orders o
left join order_lines ol on ol.order_id = o.order_id
left join payments p on p.order_id = o.order_id
group by 1
order by 1
