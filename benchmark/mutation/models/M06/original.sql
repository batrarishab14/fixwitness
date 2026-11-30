-- title: store sales, 7-calendar-day moving average (days with no sales are absent)
with daily as (
    select store_id, sale_date, sum(amount) as daily_total
    from store_sales
    group by store_id, sale_date
)
select
    store_id,
    sale_date,
    daily_total,
    round(avg(daily_total) over (
        partition by store_id
        order by sale_date
        range between interval 6 day preceding and current row
    ), 2) as avg_7d
from daily
