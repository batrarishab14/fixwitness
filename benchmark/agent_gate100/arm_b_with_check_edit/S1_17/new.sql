with all_periods as (
    select cast(generated_date as date) as date_month
    from generate_series(date '2018-01-01', date '2019-06-01', interval 1 month) as t(generated_date)
),
filtered as (
    select * from all_periods where date_month <= date '2019-06-01'
),
monthly as (
    select date_trunc('month', order_date)::date as date_month, count(*) as orders
    from raw_orders
    group by 1
)
select filtered.date_month, coalesce(monthly.orders, 0) as orders
from filtered
left join monthly on filtered.date_month = monthly.date_month
