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
),

set_values as (
    select 'web' as value_field
    union all
    select 'app' as value_field
    union all
    select 'email' as value_field
),

unique_set_values as (
    select distinct value_field from set_values
),

validation_errors as (
    select value_field
    from value_count_top_n
    where value_field not in (select value_field from unique_set_values)
)

select * from validation_errors
