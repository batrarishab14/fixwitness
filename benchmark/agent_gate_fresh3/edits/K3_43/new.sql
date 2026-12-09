select user_id from events where kind = 'click' or kind = 'view' group by user_id having count(*) >= 2
