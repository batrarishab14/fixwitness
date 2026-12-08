with mrr as (
    select * from customer_revenue_by_month
),
joined as (
    select
        date_add(date_month, interval 1 month)::date as date_month,
        customer_id,
        0::float as mrr,
        false as is_active,
        first_active_month,
        last_active_month,
        false as is_first_month,
        false as is_last_month
    from mrr
    where is_last_month = 1
)
select * from joined
