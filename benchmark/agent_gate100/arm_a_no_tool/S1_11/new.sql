select
    region,
    max(updated_at) as most_recent,
    cast(current_timestamp - interval 1 day as timestamp) as threshold
from events
group by region
having max(updated_at) < cast(current_timestamp - interval 1 day as timestamp)
    or max(updated_at) is null
