with products as (
    select *
    from products_with_aggregates
),

product_order_lines as (
    select *
    from product_order_line_aggregates
),

joined as (
    select
        products.*,
        product_order_lines.quantity_sold,
        product_order_lines.subtotal_sold,
        product_order_lines.quantity_sold_net_refunds,
        product_order_lines.subtotal_sold_net_refunds,
        product_order_lines.first_order_timestamp,
        product_order_lines.most_recent_order_timestamp,
        product_order_lines.avg_quantity_per_order_line,
        product_order_lines.product_total_discount,
        product_order_lines.product_avg_discount_per_order_line,
        product_order_lines.product_total_tax,
        product_order_lines.product_avg_tax_per_order_line
    from products
    left join product_order_lines
        on products.product_id = product_order_lines.product_id
        and products.source_relation = product_order_lines.source_relation
),

defaults_applied as (
    select
        *,
        coalesce(quantity_sold, 0) as total_quantity_sold,
        coalesce(subtotal_sold, 0) as subtotal_sold_default,
        coalesce(quantity_sold_net_refunds, 0) as quantity_sold_net_refunds_default,
        coalesce(subtotal_sold_net_refunds, 0) as subtotal_sold_net_refunds_default,
        coalesce(product_total_discount, 0) as product_total_discount_default,
        coalesce(product_total_tax, 0) as product_total_tax_default
    from joined
)

select
    product_id,
    source_relation,
    title,
    vendor,
    total_quantity_sold,
    subtotal_sold_default as subtotal_sold,
    quantity_sold_net_refunds_default as quantity_sold_net_refunds,
    subtotal_sold_net_refunds_default as subtotal_sold_net_refunds,
    first_order_timestamp,
    most_recent_order_timestamp,
    avg_quantity_per_order_line,
    product_total_discount_default as product_total_discount,
    product_avg_discount_per_order_line,
    product_total_tax_default as product_total_tax,
    product_avg_tax_per_order_line
from defaults_applied
