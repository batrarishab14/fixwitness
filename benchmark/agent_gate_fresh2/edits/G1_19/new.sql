with issue as (
    select *
    from stg_issue
),

issue_with_parent as (
    select
        issue.*,
        coalesce(cast(parent_issue_id as text), cast(epic_issue_id as text)) as revised_parent_issue_id
    from issue
),

add_parent_info as (
    select
        issue_with_parent.issue_id,
        issue_with_parent.source_relation,
        issue_with_parent.issue_key,
        issue_with_parent.issue_type,
        issue_with_parent.revised_parent_issue_id,
        parent.issue_type as parent_issue_type,
        parent.issue_key as parent_issue_key,
        coalesce(lower(parent.issue_type) = 'epic', false) as is_parent_epic
    from issue_with_parent
    left join issue_with_parent as parent
        on cast(issue_with_parent.revised_parent_issue_id as text) = cast(parent.issue_id as text)
        and issue_with_parent.source_relation = parent.source_relation
)

select *
from add_parent_info
