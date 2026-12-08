with months as (
    select distinct cast(date_trunc('month', start_date) as date) as month_start
    from subscriptions
)
select
    m.month_start,
    count(s.subscription_id) as active_subs,
    sum(s.monthly_fee) as mrr
from months m
left join subscriptions s
    on s.start_date < m.month_start + interval 1 month
    and (s.end_date is null or s.end_date >= m.month_start)
group by m.month_start
order by m.month_start
