-- A correct Databricks rewrite: datediff(end, start).
select
    priority,
    count(*) as tickets,
    sum(case when datediff(resolved_at, created_at) <= 2 then 1 else 0 end) as within_sla,
    round(avg(datediff(resolved_at, created_at)), 1) as avg_days_to_resolve
from tickets
where resolved_at is not null
group by priority
order by priority
