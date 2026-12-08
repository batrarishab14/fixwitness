with order_shipping_line as (
    select *
    from stg_order_shipping_line
)

select
    order_shipping_line.order_id,
    order_shipping_line.source_relation,
    sum(order_shipping_line.price) as shipping_price,
    sum(order_shipping_line.discounted_price) as discounted_shipping_price,
    sum((
        select sum(order_shipping_tax_line.price)
        from stg_order_shipping_tax_line as order_shipping_tax_line
        where order_shipping_tax_line.order_shipping_line_id = order_shipping_line.order_shipping_line_id
            and order_shipping_tax_line.source_relation = order_shipping_line.source_relation
    )) as shipping_tax
from order_shipping_line
group by 1, 2
