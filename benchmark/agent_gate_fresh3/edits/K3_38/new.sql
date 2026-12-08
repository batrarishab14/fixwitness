select user_id, count(event_id) from events where kind = 'click' group by user_id
