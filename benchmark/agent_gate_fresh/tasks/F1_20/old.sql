with test_data as (
    select distinct country_code as distinct_values
    from customers
    where country_code is not null
),

validation_errors as (
    select lower(distinct_values) as inconsistent_columns,
           count(distinct_values) as set_count_case_insensitive
    from test_data
    group by lower(distinct_values)
    having count(distinct_values) > 1
)

select * from validation_errors
order by inconsistent_columns
