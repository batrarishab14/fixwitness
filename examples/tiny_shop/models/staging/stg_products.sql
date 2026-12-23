select
    sku,
    name as product_name,
    category,
    price
from {{ source('raw', 'raw_products') }}
