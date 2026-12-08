select distinct user_id, kind from (select distinct user_id, kind, ts from events) e
