select
    items.order_item_id,
    items.order_id,
    items.sku,
    products.product_name,
    products.category,
    items.qty,
    items.unit_price,
    items.qty * items.unit_price as line_total
from {{ ref('stg_order_items') }} as items
left join {{ ref('stg_products') }} as products
    on items.sku = products.sku
