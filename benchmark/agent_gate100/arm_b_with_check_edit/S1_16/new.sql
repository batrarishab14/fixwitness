select
    region,
    count(*) filter (where status = 'paid') as paid,
    count(*) filter (where status = 'refunded') as refunded,
    count(*) filter (where status = 'pending') as pending
from invoices
group by region
