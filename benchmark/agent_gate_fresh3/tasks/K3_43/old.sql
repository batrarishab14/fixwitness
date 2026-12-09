select user_id from events where kind in ('click', 'view') group by user_id having count(*) >= 2
