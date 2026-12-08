with issue_field_history as (
    select *
    from int_issue_field_history
),

filtered as (
    select *
    from issue_field_history
    where (lower(field_id) = 'assignee'
        or lower(field_id) = 'resolutiondate')
        and field_value is not null
),

issue_dates as (
    select
        issue_id,
        source_relation,
        min(case when field_id = 'assignee' then updated_at end) as first_assigned_at,
        max(case when field_id = 'assignee' then updated_at end) as last_assigned_at,
        min(case when field_id = 'resolutiondate' then updated_at end) as first_resolved_at
    from filtered
    group by 1, 2
)

select *
from issue_dates
