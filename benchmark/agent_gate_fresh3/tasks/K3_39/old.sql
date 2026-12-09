select user_id, count(*) from events where kind = 'click' group by user_id
