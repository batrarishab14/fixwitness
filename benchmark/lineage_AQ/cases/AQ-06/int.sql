select
    warehouse_id,
    shipped_date,
    order_id,
    shipment_id
from {{ ref('stg') }}
where shipped_date >= '2026-01-01'
