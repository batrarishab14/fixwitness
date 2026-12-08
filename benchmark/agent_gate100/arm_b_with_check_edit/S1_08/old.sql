with unioned as (
    select * from customer_revenue_by_month
    union all
    select * from customer_churn_month
),
mrr_with_changes as (
    select
        *,
        coalesce(lag(is_active) over (partition by customer_id order by date_month), 0) as previous_month_is_active,
        coalesce(lag(mrr) over (partition by customer_id order by date_month), 0) as previous_month_mrr,
        mrr - previous_month_mrr as mrr_change
    from unioned
),
final as (
    select
        md5(cast(coalesce(cast(date_month as varchar), '') || '-' || coalesce(cast(customer_id as varchar), '') as varchar)) as id,
        *,
        case
            when is_first_month = 1 then 'new'
            when not(is_active = 1) and previous_month_is_active = 1 then 'churn'
            when is_active = 1 and not(previous_month_is_active = 1) then 'reactivation'
            when mrr_change > 0 then 'upgrade'
            when mrr_change < 0 then 'downgrade'
        end as change_category,
        least(mrr, previous_month_mrr) as renewal_amount
    from mrr_with_changes
)
select * from final
