select
    shipment_id,
    warehouse_id,
    order_id,
    shipped_date,
    carrier_status
from {{ source('raw', 'shipments') }}
where carrier_status = 'in_transit'
   or carrier_status = 'delivered'
