select
    payment_date,
    method,
    amount,
    sum(amount) over (order by payment_date) as running_total,
    sum(amount) over (
        partition by method
        order by payment_date
        rows between unbounded preceding and current row
    ) as method_running_total
from payments_daily
order by payment_date, method
