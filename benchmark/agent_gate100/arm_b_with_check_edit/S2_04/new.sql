select
    case when a.in_a is null then 'only_in_b' else 'only_in_a' end as side,
    coalesce(a.order_id, b.order_id) as order_id,
    coalesce(a.customer_id, b.customer_id) as customer_id,
    coalesce(a.status, b.status) as status,
    coalesce(a.amount, b.amount) as amount,
    coalesce(a.order_date, b.order_date) as order_date
from (select distinct *, true as in_a from orders) as a
full outer join (select distinct *, true as in_b from orders_new) as b
    on a.order_id is not distinct from b.order_id
   and a.customer_id is not distinct from b.customer_id
   and a.status is not distinct from b.status
   and a.amount is not distinct from b.amount
   and a.order_date is not distinct from b.order_date
where a.in_a is null or b.in_b is null
