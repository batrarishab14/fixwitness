select
    subscription_id,
    account_id,
    plan_tier,
    monthly_fee_usd,
    is_active
from {{ source('raw', 'subscriptions') }}
where is_test_account = false
