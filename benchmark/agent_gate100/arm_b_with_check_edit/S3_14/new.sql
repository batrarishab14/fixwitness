select months.m, sum(s.monthly_amount) as mrr
from (select cast(unnest(generate_series(date '2023-01-01', date '2024-12-01', interval 1 month)) as date) as m) as months
join subscriptions as s
  on s.start_date <= months.m and (s.end_date is null or s.end_date > months.m)
group by months.m
order by months.m
