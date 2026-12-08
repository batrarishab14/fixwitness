select distinct on (id) *
from events
order by id, updated_at desc
