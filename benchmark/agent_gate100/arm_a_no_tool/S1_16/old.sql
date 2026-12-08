select
    region,
    sum(case when status = 'paid' then 1 else 0 end) as paid,
    sum(case when status = 'refunded' then 1 else 0 end) as refunded,
    sum(case when status = 'pending' then 1 else 0 end) as pending
from invoices
group by region
