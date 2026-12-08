with window_functions as (
    select
        customer_id as partition_by_col,
        start_date as lower_bound,
        end_date as upper_bound,
        lead(start_date) over (partition by customer_id order by start_date, end_date) as next_lower_bound,
        row_number() over (partition by customer_id order by start_date desc, end_date desc) = 1 as is_last_record
    from subscription_periods
),
calc as (
    select
        *,
        coalesce(lower_bound < upper_bound, false) as lower_bound_less_than_upper_bound,
        coalesce(upper_bound <= next_lower_bound, is_last_record, false) as upper_bound_less_than_or_equal_to_next_lower_bound
    from window_functions
),
validation_errors as (
    select * from calc
    where not(lower_bound_less_than_upper_bound and upper_bound_less_than_or_equal_to_next_lower_bound)
)
select * from validation_errors
