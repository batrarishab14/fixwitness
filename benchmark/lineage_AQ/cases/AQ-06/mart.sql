select
    warehouse_id,
    count(distinct order_id) as shipped_orders,
    count(shipment_id) as total_shipments
from {{ ref('int') }}
group by warehouse_id
