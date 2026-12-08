with qualifying_orders as (
    select customer_id
    from orders
    where status <> 'cancelled'
)
select
    c.customer_id,
    c.customer_name,
    c.region
from customers c
where c.customer_id not in (
    select customer_id
    from qualifying_orders
)
order by c.customer_id
