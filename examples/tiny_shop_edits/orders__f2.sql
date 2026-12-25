-- Downstream models and dashboards must keep getting the same results.
with orders as (

    select * from {{ ref('stg_orders') }}

),

item_totals as (

    select
        order_id,
        count(*) as item_count,
        sum(qty * unit_price) as items_total
    from {{ ref('stg_order_items') }}
    group by 1

)

select
    orders.order_id,
    orders.customer_id,
    orders.status,
    orders.amount,
    orders.ordered_at,
    item_totals.item_count,
    item_totals.items_total
from orders
left join item_totals
    on orders.order_id = item_totals.order_id
where coalesce(lower(orders.status), '') not in ('test', 'cancelled', 'canceled', 'returned')
  and coalesce(orders.amount, 0) <> 0
