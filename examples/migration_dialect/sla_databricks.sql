-- The same report rewritten for Databricks. Databricks' two-argument datediff is datediff(end, start);
-- this rewrite kept Snowflake's start-then-end order, a common migration mistake.
select
    priority,
    count(*) as tickets,
    sum(case when datediff(created_at, resolved_at) <= 2 then 1 else 0 end) as within_sla,
    round(avg(datediff(created_at, resolved_at)), 1) as avg_days_to_resolve
from tickets
where resolved_at is not null
group by priority
order by priority
