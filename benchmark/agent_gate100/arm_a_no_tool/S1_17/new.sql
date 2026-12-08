with all_periods as (
    select cast(gs as date) as date_month
    from generate_series(date '2018-01-01', date '2019-06-01', interval 1 month) as t(gs)
),
monthly as (
    select date_trunc('month', order_date)::date as date_month, count(*) as orders
    from raw_orders
    group by 1
)
select all_periods.date_month, coalesce(monthly.orders, 0) as orders
from all_periods
left join monthly on all_periods.date_month = monthly.date_month
