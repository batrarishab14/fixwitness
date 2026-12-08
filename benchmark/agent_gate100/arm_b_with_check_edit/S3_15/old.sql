select count(*) as churned_customers, sum(mrr) as churned_mrr
from monthly_mrr
where month = date '2024-05-01'
  and customer_id not in (select customer_id from monthly_mrr where month = date '2024-06-01')
