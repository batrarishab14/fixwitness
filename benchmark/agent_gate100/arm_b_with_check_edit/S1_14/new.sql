with window_functions as (
    select
        customer_id as partition_by_col,
        start_date as lower_bound,
        end_date as upper_bound,
        lead(start_date) over (partition by customer_id order by start_date, end_date) as next_lower_bound,
        row_number() over (partition by customer_id order by start_date desc, end_date desc) = 1 as is_last_record
    from subscription_periods
),
validation_errors as (
    select * from window_functions
    where not(
        coalesce(lower_bound < upper_bound, false)
        and coalesce(upper_bound <= next_lower_bound, is_last_record, false)
    )
)
select * from validation_errors
