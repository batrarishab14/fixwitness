select user_id, count(*) from events e where event_ts >= timestamp '2026-01-02' group by user_id
