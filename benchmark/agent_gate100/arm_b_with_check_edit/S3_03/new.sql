select u.*
from users u
where u.id is not null
  and not exists (
    select 1 from (select min(id) as id from users group by email) m
    where m.id = u.id or m.id is null
  )
