-- rewrite: the same moving average as a self-join with a date range instead of a window frame
with daily as (
    select store_id, sale_date, sum(amount) as daily_total from store_sales group by 1, 2
)
select a.store_id, a.sale_date, a.daily_total, round(avg(b.daily_total), 2) as avg_7d
from daily a
join daily b on b.store_id = a.store_id and b.sale_date between a.sale_date - 6 and a.sale_date
group by a.store_id, a.sale_date, a.daily_total
