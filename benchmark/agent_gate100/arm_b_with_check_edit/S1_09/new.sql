select *
from events
qualify row_number() over (partition by id order by updated_at desc) = 1
    and id is not null
    and updated_at is not null
    and payload is not null
    and region is not null
