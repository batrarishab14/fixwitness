-- title: support SLA report: tickets resolved within 2 days, by priority
with resolved as (
    select
        lower(trim(priority)) as priority,
        datediff('day', created_at, resolved_at) as days_to_resolve
    from tickets
    where resolved_at is not null
)
select
    priority,
    count(*) as resolved_tickets,
    sum(case when days_to_resolve <= 2 then 1 else 0 end) as within_sla,
    round(avg(days_to_resolve), 1) as avg_days_to_resolve
from resolved
group by priority
