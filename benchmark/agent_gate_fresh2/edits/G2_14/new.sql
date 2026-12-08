select
    user_id,
    event_type,
    count(*) as events,
    avg(duration_s) as avg_duration
from web_events
where event_type <> 'heartbeat'
group by user_id, event_type
having count(*) >= 2
order by user_id, event_type
