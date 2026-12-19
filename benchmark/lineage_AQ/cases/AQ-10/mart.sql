select
    merchant_id,
    sum(tx_count) as settled_tx_count,
    sum(gross_volume_usd) as annual_volume_usd
from {{ ref('int') }}
group by merchant_id
