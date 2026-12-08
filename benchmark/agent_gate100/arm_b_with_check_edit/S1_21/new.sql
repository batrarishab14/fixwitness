select
    my_data.field_1,
    my_data.field_2,
    my_data.field_3,
    case
        when my_data.cancellation_date is null
            and my_data.expiration_date is not null
            then my_data.expiration_date
        when my_data.cancellation_date is null
            then my_data.start_date + 7
        else my_data.cancellation_date
    end as cancellation_date,
    sum(some_cte.field_4) as total_field_4,
    max(some_cte.field_5) as max_field_5
from my_data
left join some_cte on my_data.id = some_cte.id
where my_data.field_1 = 'abc' and my_data.field_2 in ('def', 'ghi')
group by
    my_data.id, my_data.field_1, my_data.field_2, my_data.field_3,
    my_data.cancellation_date, my_data.expiration_date, my_data.start_date
