with fscl_year_w13 as (
    select
        f.*,
        mod(cast((f.fiscal_week_of_year - 1) as integer), 13) as w13_number,
        cast(least(floor((f.fiscal_week_of_year - 1) / 13.0), 3) as integer) as quarter_number
    from fiscal_dates f
),

fscl_periods as (
    select
        f.date_day,
        f.fiscal_year_number,
        f.week_start_date,
        f.week_end_date,
        f.fiscal_week_of_year,
        case
            when f.fiscal_week_of_year = 53 then 3
            when f.w13_number between 0 and 3 then 1
            when f.w13_number between 4 and 8 then 2
            when f.w13_number between 9 and 12 then 3
        end as period_of_quarter,
        f.quarter_number
    from fscl_year_w13 f
),

fscl_periods_quarters as (
    select
        f.*,
        cast((f.quarter_number * 3) + f.period_of_quarter as integer) as fiscal_period_number
    from fscl_periods f
)

select
    date_day,
    fiscal_year_number,
    week_start_date,
    week_end_date,
    fiscal_week_of_year,
    dense_rank() over (partition by fiscal_period_number order by fiscal_week_of_year) as fiscal_week_of_period,
    fiscal_period_number,
    quarter_number + 1 as fiscal_quarter_number,
    period_of_quarter as fiscal_period_of_quarter
from fscl_periods_quarters
order by 1, 2
