select id, email, name, created_at from users where id is not null qualify row_number() over (partition by email order by id) = 1
