select user_id, session_id, min(ts) as session_start, max(ts) as session_end, count(*) as events
from (
  select s.user_id, s.ts, sum(case when s.prev_ts is null or s.ts - s.prev_ts > interval 30 minute then 1 else 0 end) over (partition by s.user_id order by s.ts) as session_id
  from (select user_id, ts, lag(ts) over (partition by user_id order by ts) as prev_ts from events) s
) x
group by user_id, session_id
