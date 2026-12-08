with recency as (
    select
        region,
        max(updated_at) as most_recent
    from events
    group by region
)
select
    region,
    most_recent,
    cast(current_timestamp - interval 1 day as timestamp) as threshold
from recency
where most_recent < cast(current_timestamp - interval 1 day as timestamp)
   or most_recent is null
