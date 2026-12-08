with order_discount_code as (
    select *
    from stg_order_discount_code
),

orders as (
    select *
    from shopify_orders
),

orders_pre_aggregated as (
    select
        order_id,
        source_relation,
        customer_id,
        email,
        max(total_line_items_price) as total_line_items_price,
        max(shipping_cost) as shipping_cost,
        max(refund_subtotal + refund_total_tax) as refund_amount
    from orders
    group by 1, 2, 3, 4
),

orders_aggregated as (
    select
        order_discount_code.code,
        order_discount_code.type,
        order_discount_code.source_relation,
        avg(order_discount_code.amount) as avg_order_discount_amount,
        sum(order_discount_code.amount) as total_order_discount_amount,
        max(orders_pre_aggregated.total_line_items_price) as total_order_line_items_price,
        max(orders_pre_aggregated.shipping_cost) as total_order_shipping_cost,
        max(orders_pre_aggregated.refund_amount) as total_order_refund_amount,
        count(distinct orders_pre_aggregated.customer_id) as count_customers,
        count(distinct orders_pre_aggregated.email) as count_customer_emails,
        count(distinct order_discount_code.order_id) as count_orders
    from order_discount_code
    join orders_pre_aggregated
        on order_discount_code.order_id = orders_pre_aggregated.order_id
        and order_discount_code.source_relation = orders_pre_aggregated.source_relation
    group by 1, 2, 3
)

select *
from orders_aggregated
