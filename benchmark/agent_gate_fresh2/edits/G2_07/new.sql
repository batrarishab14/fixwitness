with order_detail as (
    select
        cast(date_trunc('month', o.order_date) as date) as order_month,
        o.order_id,
        ol.line_id,
        ol.sku,
        p.payment_id,
        p.amount
    from orders o
    left join order_lines ol on ol.order_id = o.order_id
    left join payments p on p.order_id = o.order_id
)
select
    order_month,
    count(distinct order_id) as orders_count,
    count(distinct sku) as skus_sold,
    count(line_id) as line_count,
    count(distinct payment_id) as payment_count,
    sum(amount) as paid_amount
from order_detail
group by order_month
order by order_month
