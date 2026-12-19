select
    tx_id,
    merchant_id,
    tx_date,
    status,
    amount_usd
from {{ source('raw', 'card_transactions') }}
where tx_date >= '2026-01-01'
  and tx_date <= '2026-12-31'
  and status <> 'void'
  and status <> 'reversed'
