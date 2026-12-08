with abandoned_checkout as (
    select *
    from stg_abandoned_checkout
    where not coalesce(is_deleted, false)
),

abandoned_checkout_aggregates as (
    select
        source_relation,
        cast(date_trunc('day', created_at) as date) as date_day,
        count(distinct checkout_id) as count_abandoned_checkouts,
        count(distinct customer_id) as count_customers_abandoned_checkout,
        count(distinct email) as count_customer_emails_abandoned_checkout
    from abandoned_checkout
    group by source_relation, cast(date_trunc('day', created_at) as date)
)

select *
from abandoned_checkout_aggregates
