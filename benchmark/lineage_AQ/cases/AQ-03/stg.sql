select
    order_id,
    line_item_id,
    store_id,
    order_date,
    net_price
from {{ source('raw', 'order_lines') }}
where line_status <> 'voided'
