with timezone as (
    select *
    from stg_time_zone
),

daylight_time as (
    select *
    from stg_daylight_time
),

timezone_with_dt as (
    select
        timezone.*,
        daylight_time.daylight_start_utc,
        daylight_time.daylight_end_utc,
        daylight_time.daylight_offset_minutes
    from timezone
    left join daylight_time
        on timezone.time_zone = daylight_time.time_zone
        and timezone.source_relation = daylight_time.source_relation
),

order_timezone_dt as (
    select
        *,
        lag(daylight_end_utc, 1) over (partition by time_zone, source_relation order by daylight_end_utc asc) as last_daylight_end_utc,
        lead(daylight_start_utc, 1) over (partition by time_zone, source_relation order by daylight_start_utc asc) as next_daylight_start_utc
    from timezone_with_dt
),

split_timezones as (
    select
        source_relation,
        time_zone,
        standard_offset_minutes as offset_minutes,
        coalesce(cast(last_daylight_end_utc as timestamp), cast('1970-01-01' as timestamp)) as valid_from,
        coalesce(cast(daylight_start_utc as timestamp), timestamp '2100-01-01 00:00:00') as valid_until
    from order_timezone_dt

    union all

    select
        source_relation,
        time_zone,
        standard_offset_minutes + daylight_offset_minutes as offset_minutes,
        cast(daylight_start_utc as timestamp) as valid_from,
        cast(daylight_end_utc as timestamp) as valid_until
    from order_timezone_dt
    where daylight_start_utc is not null
)

select *
from split_timezones
