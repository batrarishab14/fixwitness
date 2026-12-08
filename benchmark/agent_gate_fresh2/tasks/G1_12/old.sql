with comment as (
    select *
    from stg_comment
    order by issue_id, created_at asc
),

jira_user as (
    select *
    from stg_user
),

agg_comments as (
    select
        comment.issue_id,
        comment.source_relation,
        count(comment.comment_id) as count_comments,
        string_agg(
            cast(comment.created_at as text) || '  -  ' || jira_user.user_display_name || ':  ' || comment.body,
            '\n'
        ) as conversation
    from comment
    inner join jira_user
        on comment.author_user_id = jira_user.user_id
        and comment.source_relation = jira_user.source_relation
    group by 1, 2
)

select *
from agg_comments
