-- rewrite: one SELECT, date subtraction instead of datediff
select
    lower(trim(priority)) as priority,
    count(*) as resolved_tickets,
    sum(case when (resolved_at - created_at) > 2 then 0 else 1 end) as within_sla,
    round(avg(resolved_at - created_at), 1) as avg_days_to_resolve
from tickets
where resolved_at is not null
group by 1
