with event_days as (
    select event_id, user_id, event_date
    from events
    where event_date is not null
),

weekly as (
    select cast(cast(date_trunc('week', event_date + 1) as date) - 1 as date) as week_start,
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
