select user_id, min(day) as streak_start, max(day) as streak_end, count(*) as days from (
  select user_id, day, day - cast(row_number() over (partition by user_id order by day) as integer) as g from logins
) t group by user_id, g
