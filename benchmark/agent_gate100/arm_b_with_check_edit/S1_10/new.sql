select * exclude (rn)
from (
    select *, row_number() over (partition by id order by updated_at desc) as rn
    from events
) as ranked
where rn = 1
