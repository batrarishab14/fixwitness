select
    d.field_1,
    d.field_2,
    d.field_3,
    case
        when d.cancellation_date is null and d.expiration_date is not null then d.expiration_date
        when d.cancellation_date is null then d.start_date + 7
        else d.cancellation_date
    end as cancellation_date,
    s.total_field_4,
    s.max_field_5
from my_data as d
left join (
    select c.id, sum(c.field_4) as total_field_4, max(c.field_5) as max_field_5
    from some_cte as c
    where c.id in (
        select f.id from my_data as f
        where f.field_1 = 'abc' and f.field_2 in ('def', 'ghi')
    )
    group by c.id
) as s on d.id = s.id
where d.field_1 = 'abc' and d.field_2 in ('def', 'ghi')
