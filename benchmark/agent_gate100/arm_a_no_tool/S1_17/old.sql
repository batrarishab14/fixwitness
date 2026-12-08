with rawdata as (
    select i as generated_number from generate_series(1, 18) as t(i)
),
all_periods as (
    select (date '2018-01-01' + to_months(cast(row_number() over (order by generated_number) - 1 as integer)))::date as date_month
    from rawdata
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
