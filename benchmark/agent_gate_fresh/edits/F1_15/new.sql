with monthly as (
    select customer_id,
           date_trunc('month', order_date) as month_start,
           coalesce(sum(amount), 0) as total_amount,
           count(*) as order_count
    from orders
    where status <> 'cancelled'
    group by customer_id, month_start
)

select customer_id,
       strftime(month_start, '%b') as month_short,
       strftime(month_start, '%B') as month_long,
       total_amount,
       order_count
from monthly
order by customer_id, month_start
