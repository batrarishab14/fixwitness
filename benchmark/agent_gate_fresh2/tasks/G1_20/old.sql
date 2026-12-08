with issue as (
    select
        issue_id,
        source_relation,
        issue_key,
        issue_type,
        parent_issue_id
    from stg_issue
),

childless_issues as (
    select
        issue_id,
        source_relation,
        issue_key,
        issue_type
    from issue
    where issue_id not in (
        select parent_issue_id
        from issue
    )
)

select *
from childless_issues
