select user_id, count(*) as clicks from events where kind = 'click' group by user_id
