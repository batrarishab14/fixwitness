select
    coalesce(segment, 'unverified') as segment,
    count(subscription_id) as active_subscriptions,
    sum(monthly_fee_usd) as mrr_usd
from {{ ref('int') }}
group by coalesce(segment, 'unverified')
