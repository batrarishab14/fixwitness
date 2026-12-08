select user_id, max(event_ts) as first_seen from events group by user_id
