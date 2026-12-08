with
my_data_cte as (
    select id, field_1, field_2, field_3, cancellation_date, expiration_date, start_date
    from my_data
),
some_cte_rows as (
    select id, field_4, field_5 from some_cte
),
some_cte_agg as (
    select id, sum(field_4) as total_field_4, max(field_5) as max_field_5
    from some_cte_rows
    group by 1
),
joined as (
    select
        my_data_cte.field_1,
        my_data_cte.field_2,
        my_data_cte.field_3,
        case
            when my_data_cte.cancellation_date is null
                and my_data_cte.expiration_date is not null
                then expiration_date
            when my_data_cte.cancellation_date is null
                then my_data_cte.start_date + 7
            else my_data_cte.cancellation_date
        end as cancellation_date,
        some_cte_agg.total_field_4,
        some_cte_agg.max_field_5
    from my_data_cte
    left join some_cte_agg on my_data_cte.id = some_cte_agg.id
    where my_data_cte.field_1 = 'abc' and
        (
            my_data_cte.field_2 = 'def' or
            my_data_cte.field_2 = 'ghi'
        )
)
select * from joined
