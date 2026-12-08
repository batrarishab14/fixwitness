select
    user_id,
    event_type,
    count(*) as events,
    avg(duration_s) as avg_duration
from web_events
group by user_id, event_type
having event_type <> 'heartbeat'
    and count(*) >= 2
order by user_id, event_type
