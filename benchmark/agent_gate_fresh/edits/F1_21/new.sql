with value_counts as (
    select coalesce(channel, 'unknown') as value_field,
           count(*) as value_count
    from sessions
    group by coalesce(channel, 'unknown')
),

value_counts_ranked as (
    select *,
           row_number() over (order by value_count desc) as value_count_rank
    from value_counts
),

value_count_top_n as (
    select value_field
    from value_counts_ranked
    where value_count_rank = 2
)

select value_field
from value_count_top_n
where value_field not in ('web', 'app', 'email')
