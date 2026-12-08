with active_orders as (
    select customer, amount
    from orders
    where status <> 'cancelled'
),
customer_totals as (
    select
        customer,
        sum(amount) as total,
        count(*) as n
    from active_orders
    group by customer
)
select customer, total, n
from customer_totals
where total > 100
