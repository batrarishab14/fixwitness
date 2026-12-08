with months as (
    select distinct cast(date_trunc('month', start_date) as date) as month_start
    from subscriptions
),
month_bounds as (
    select
        month_start,
        cast(month_start + interval 1 month as date) as next_month_start
    from months
)
select
    mb.month_start,
    count(s.subscription_id) as active_subs,
    sum(s.monthly_fee) as mrr
from month_bounds mb
left join subscriptions s
    on s.start_date < mb.next_month_start
    and (s.end_date is null or s.end_date >= mb.month_start)
group by mb.month_start
order by mb.month_start
