select
    s.subscription_id,
    s.account_id,
    a.segment,
    s.monthly_fee_usd
from {{ ref('stg') }} as s
inner join {{ source('raw', 'verified_accounts') }} as a
    on s.account_id = a.account_id
where s.is_active = true
