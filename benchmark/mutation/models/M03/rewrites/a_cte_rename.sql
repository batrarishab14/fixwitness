-- rewrite: month computed once in the first CTE, aggregates renamed, shares computed in a separate CTE
with base as (
    select
        lower(coalesce(c.region, 'unknown')) as reg,
        date_trunc('month', o.order_date) as m,
        o.amount as amt
    from orders as o
    left join customers as c using (customer_id)
    where lower(o.status) = 'completed'
      and o.order_date between date '2025-01-01' and date '2025-11-30'
),
agg as (
    select reg, m, count(*) as n, sum(amt) as total from base group by reg, m
),
shares as (
    select *, sum(total) over (partition by m) as month_total from agg
)
select
    reg as region,
    m as order_month,
    n as orders,
    round(total, 2) as revenue,
    round(total / n, 2) as avg_order_value,
    round(100.0 * total / month_total, 1) as pct_of_month
from shares
