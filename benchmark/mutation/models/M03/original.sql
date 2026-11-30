-- title: revenue by region and month, with each region's share of the month
with completed as (
    select o.order_id, o.order_date, o.amount, lower(coalesce(c.region, 'unknown')) as region
    from orders o
    left join customers c on c.customer_id = o.customer_id
    where lower(o.status) = 'completed'
      and o.order_date >= date '2025-01-01'
      and o.order_date <= date '2025-11-30'
),
monthly as (
    select
        region,
        date_trunc('month', order_date) as order_month,
        count(*) as orders,
        sum(amount) as revenue
    from completed
    group by region, date_trunc('month', order_date)
)
select
    region,
    order_month,
    orders,
    round(revenue, 2) as revenue,
    round(revenue / orders, 2) as avg_order_value,
    round(100.0 * revenue / sum(revenue) over (partition by order_month), 1) as pct_of_month
from monthly
