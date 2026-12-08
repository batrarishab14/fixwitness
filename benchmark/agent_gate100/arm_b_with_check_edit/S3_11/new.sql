select user_id, session_id, min(ts) as session_start, max(ts) as session_end, count(*) as events
from (
  select user_id, ts,
         sum(case when prev_ts is null or ts - prev_ts > interval 30 minute then 1 else 0 end)
           over (partition by user_id order by ts) as session_id
  from (select user_id, ts, lag(ts) over (partition by user_id order by ts) as prev_ts from events) l
) s
group by user_id, session_id
