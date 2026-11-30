-- rewrite: named window, columns renamed in the CTE
with d as (
    select sale_date as sale_date, store_id as store_id, sum(amount) as daily_total
    from store_sales
    group by all
)
select store_id, sale_date, daily_total,
       round(avg(daily_total) over w, 2) as avg_7d
from d
window w as (partition by store_id order by sale_date range between interval 6 day preceding and current row)
