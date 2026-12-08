with event_days as (
    select event_id, user_id, event_date
    from events
    where event_date is not null
),

weekly as (
    select event_date - cast(date_part('dow', event_date) as integer) as week_start,
           user_id,
           count(*) as event_count
    from event_days
    group by 1, 2
)

select week_start,
       count(distinct user_id) as active_users,
       coalesce(sum(event_count), 0) as total_events
from weekly
group by week_start
order by week_start
