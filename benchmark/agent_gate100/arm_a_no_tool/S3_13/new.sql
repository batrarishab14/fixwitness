with user_days as (
  select user_id, list(distinct activity_date) as days
  from activity
  group by user_id
),
user_day_rows as (
  select user_id, unnest(days) as day, days
  from user_days
)
select day,
       count(distinct user_id) as active,
       count(distinct case when list_contains(days, day + 7) then user_id end) as retained_d7
from user_day_rows
group by day
order by day
