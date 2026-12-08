select
    payment_method,
    count(*) as n_charges,
    sum(amount) as total_amount
from charge
where (status = 'succeeded' or status = 'pending' or status = 'requires_capture')
    and currency = 'usd'
group by payment_method
having sum(amount) > 0
order by payment_method;
