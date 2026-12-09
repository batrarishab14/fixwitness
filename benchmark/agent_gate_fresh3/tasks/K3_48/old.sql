select user_id, count(*) from events e where event_ts >= timestamp '2026-01-01 00:00:00' group by user_id
