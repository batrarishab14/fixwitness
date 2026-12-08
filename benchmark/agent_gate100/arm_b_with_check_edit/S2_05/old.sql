with recency as (
  select max(order_date) as most_recent from orders
),
threshold as (
  select current_date - interval 7 day as cutoff
)
select recency.most_recent, threshold.cutoff
from recency cross join threshold
where recency.most_recent < threshold.cutoff
