-- rewrite: staging CTE renamed, boolean aggregation instead of CASE, columns reordered inside the CTE
with t as (
    select
        datediff('day', created_at, resolved_at) as d,
        lower(trim(priority)) as p
    from tickets
    where not (resolved_at is null)
)
select
    p as priority,
    count(d) as resolved_tickets,
    count(*) filter (where d <= 2) as within_sla,
    round(avg(d), 1) as avg_days_to_resolve
from t
group by p
