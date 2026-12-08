select
    payment_date,
    method,
    amount,
    sum(amount) over by_date as running_total,
    sum(amount) over by_method as method_running_total
from payments_daily
window
    by_date as (order by payment_date),
    by_method as (
        partition by method
        order by payment_date
        rows between unbounded preceding and current row
    )
order by payment_date, method
