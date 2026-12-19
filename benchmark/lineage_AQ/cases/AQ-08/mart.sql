select
    billing_month,
    count(billing_id) as finalized_bills,
    sum(net_fee) as total_net_revenue
from {{ ref('int') }}
group by billing_month
