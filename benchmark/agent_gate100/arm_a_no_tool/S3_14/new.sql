with month_list as (
  select cast(unnest(generate_series(date '2023-01-01', date '2024-12-01', interval 1 month)) as date) as m
),
subs as (
  -- drop subscriptions that cannot be active in any month of the range
  select start_date, end_date, monthly_amount
  from subscriptions
  where start_date <= date '2024-12-01'
    and (end_date is null or end_date > date '2023-01-01')
)
select ml.m, sum(s.monthly_amount) as mrr
from month_list ml
join subs s
  on s.start_date <= ml.m
 and (s.end_date is null or s.end_date > ml.m)
group by ml.m
order by ml.m
