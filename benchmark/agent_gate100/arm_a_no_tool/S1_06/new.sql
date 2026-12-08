select
    (date_month + interval 1 month)::date as date_month,
    customer_id,
    0::float as mrr,
    false as is_active,
    first_active_month,
    last_active_month,
    false as is_first_month,
    false as is_last_month
from customer_revenue_by_month
where is_last_month = 1
