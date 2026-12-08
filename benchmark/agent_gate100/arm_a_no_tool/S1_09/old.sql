with row_numbered as (
    select
        _inner.*,
        row_number() over (partition by id order by updated_at desc) as rn
    from events as _inner
)
select distinct data.*
from events as data
natural join row_numbered
where row_numbered.rn = 1
