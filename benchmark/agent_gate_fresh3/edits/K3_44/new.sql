select user_id from events where kind = 'click' group by user_id having count(*) >= 2
