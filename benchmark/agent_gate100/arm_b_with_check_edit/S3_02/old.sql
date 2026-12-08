select u.id, u.email, u.name, u.created_at
from users u join (select min(id) as id from users group by email) m on u.id = m.id
