with shift_days as (
    select shift_id, worked_on, hours
    from shifts
    where worked_on is not null
),

dow_numbers as (
    select shift_id, worked_on, hours,
           cast(date_part('isodow', worked_on) as integer) as iso_dow,
           case
               when date_part('dow', worked_on) = 0 then 1
               else cast(date_part('dow', worked_on) + 1 as integer)
           end as sunday_first_dow
    from shift_days
)

select iso_dow,
       sunday_first_dow,
       count(*) as shift_count,
       coalesce(sum(hours), 0) as total_hours
from dow_numbers
group by iso_dow, sunday_first_dow
order by iso_dow
