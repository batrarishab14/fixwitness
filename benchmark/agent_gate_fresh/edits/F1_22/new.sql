with data_example as (
    select idx, date_col, col_numeric_a
    from measurements
)

select
    *,
    sum(col_numeric_a) over (per_idx order by date_col) as rolling_sum_increasing,
    sum(col_numeric_a) over (per_idx order by date_col desc) as rolling_sum_decreasing
from data_example
window per_idx as (partition by idx)
order by idx, date_col
