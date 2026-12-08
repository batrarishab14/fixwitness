select count(*) as churned_customers,
       sum(m.mrr) as churned_mrr
from monthly_mrr m
left join monthly_mrr j
  on j.customer_id = m.customer_id
 and j.month = date '2024-06-01'
where m.month = date '2024-05-01'
  and m.customer_id is not null
  and j.customer_id is null
