select
    id as order_item_id,
    order_id,
    sku,
    qty,
    unit_price
from {{ source('raw', 'raw_order_items') }}
