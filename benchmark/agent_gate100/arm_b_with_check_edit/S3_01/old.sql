select id, email, name, created_at from (
  select u.*, row_number() over (partition by email order by id) as rn from users u
) t where rn = 1
