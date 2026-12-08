with lagged as (
  select user_id, ts, lag(ts) over (partition by user_id order by ts) as prev_ts from events),
flagged as (
  select user_id, ts, case when prev_ts is null or ts - prev_ts > interval 30 minute then 1 else 0 end as new_session from lagged),
sessions as (
  select user_id, ts, sum(new_session) over (partition by user_id order by ts) as session_id from flagged)
select user_id, session_id, min(ts) as session_start, max(ts) as session_end, count(*) as events
from sessions group by user_id, session_id
