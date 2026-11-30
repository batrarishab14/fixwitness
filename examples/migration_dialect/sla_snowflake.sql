-- SLA report as it runs on Snowflake today.
select
    priority,
    count(*) as tickets,
    sum(case when datediff('day', created_at, resolved_at) <= 2 then 1 else 0 end) as within_sla,
    round(avg(datediff('day', created_at, resolved_at)), 1) as avg_days_to_resolve
from tickets
where resolved_at is not null
group by priority
order by priority
