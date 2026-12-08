select distinct user_id, ts
from (
  select user_id, ts from web_events
  union all
  select user_id, ts from app_events
) t
