select
    merchant_id,
    tx_date,
    count(tx_id) as tx_count,
    sum(amount_usd) as gross_volume_usd
from {{ ref('stg') }}
where status = 'settled'
group by merchant_id, tx_date
