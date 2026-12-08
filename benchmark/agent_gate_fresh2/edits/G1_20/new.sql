with issue as (
    select
        issue_id,
        source_relation,
        issue_key,
        issue_type,
        parent_issue_id
    from stg_issue
),

parent_ids as (
    select distinct parent_issue_id
    from issue
),

childless_issues as (
    select
        issue.issue_id,
        issue.source_relation,
        issue.issue_key,
        issue.issue_type
    from issue
    left join parent_ids
        on issue.issue_id = parent_ids.parent_issue_id
    where parent_ids.parent_issue_id is null
)

select *
from childless_issues
