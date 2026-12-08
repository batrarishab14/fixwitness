with monthly as (
    select customer_id,
           date_trunc('month', order_date) as month_start,
           sum(amount) as total_amount,
           count(*) as order_count
    from orders
    where status <> 'cancelled'
    group by customer_id, date_trunc('month', order_date)
)

select customer_id,
       substr(monthname(month_start), 1, 3) as month_short,
       monthname(month_start) as month_long,
       coalesce(total_amount, 0) as total_amount,
       order_count
from monthly
where order_count > 0
order by customer_id, month_start
