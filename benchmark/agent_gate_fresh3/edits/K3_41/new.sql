select user_id, min(event_ts) as first_seen from events group by 1
