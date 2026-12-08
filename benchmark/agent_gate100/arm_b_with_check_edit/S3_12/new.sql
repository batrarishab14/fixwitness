select
  c.cohort_month,
  date_diff('month', c.cohort_month, date_trunc('month', a.activity_date)) as month_n,
  count(distinct a.user_id) as users
from (
  select user_id, date_trunc('month', min(activity_date)) as cohort_month
  from activity
  group by user_id
) as c
join activity as a
  on a.user_id = c.user_id
group by 1, 2
order by 1, 2
