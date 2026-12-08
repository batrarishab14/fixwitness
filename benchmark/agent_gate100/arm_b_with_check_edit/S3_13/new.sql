select day,
       count(distinct user_id) as active,
       count(distinct user_id) filter (where retained) as retained_d7
from (
  select activity_date as day,
         user_id,
         list_contains(list(activity_date) over (partition by user_id), activity_date + 7) as retained
  from activity
) t
group by day
