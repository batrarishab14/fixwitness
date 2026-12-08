with users as (
    select *
    from stg_user
),

user_tags as (
    select *
    from stg_user_tag
),

user_tag_aggregate as (
    select
        user_tags.user_id,
        source_relation,
        string_agg(user_tags.tags, ', ') as user_tags
    from user_tags
    group by 1, 2
),

final as (
    select
        users.*,
        case
            when users.role in ('agent', 'admin') then true
            when users.role is not null then false
        end as is_internal_role,
        user_tag_aggregate.user_tags
    from users
    left join user_tag_aggregate
        on users.user_id = user_tag_aggregate.user_id
        and users.source_relation = user_tag_aggregate.source_relation
)

select *
from final
