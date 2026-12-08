with epic_field_history as (
    select *
    from int_issue_field_history
    where lower(field_name) like 'epic%link'
),

order_epic_links as (
    select
        issue_id,
        source_relation,
        field_value as epic_issue_id,
        row_number() over (partition by issue_id, source_relation order by updated_at desc) as row_num
    from epic_field_history
),

last_epic_link as (
    select
        issue_id,
        source_relation,
        epic_issue_id
    from order_epic_links
    where row_num = 1
)

select *
from last_epic_link
