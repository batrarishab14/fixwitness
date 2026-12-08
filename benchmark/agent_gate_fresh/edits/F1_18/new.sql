select max(cast(event_ts as timestamp)) as max_timestamp
from events
where cast(event_ts as timestamp) <= current_timestamp
  and region = 'EU'
having coalesce(max(cast(event_ts as timestamp)), cast('1970-01-01' as timestamp))
    < cast(current_timestamp - to_days(2) as timestamp)
