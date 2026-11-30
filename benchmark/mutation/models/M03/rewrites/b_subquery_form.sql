-- rewrite: customers pre-reduced to one row per id, filter moved into the join, nested subqueries
select
    region, order_month, orders,
    round(revenue, 2) as revenue,
    round(revenue / orders, 2) as avg_order_value,
    round(100.0 * revenue / sum(revenue) over (partition by order_month), 1) as pct_of_month
from (
    select
        coalesce(lower(c.region), 'unknown') as region,
        date_trunc('month', o.order_date) as order_month,
        count(o.order_id) as orders,
        sum(o.amount) as revenue
    from customers c
    right join (
        select * from orders
        where lower(status) = 'completed' and order_date >= '2025-01-01' and order_date < '2025-12-01'
    ) o on o.customer_id = c.customer_id
    group by 1, 2
) x
