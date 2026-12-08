select * from users where id not in (select min(id) from users group by email)
