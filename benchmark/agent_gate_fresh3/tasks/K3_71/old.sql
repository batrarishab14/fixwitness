select user_id, count(*) from events where kind = 'view' group by user_id having count(*) > 3
