select user_id, count(*) from events e where event_ts > timestamp '2025-12-31 23:59:59.999999' group by user_id
