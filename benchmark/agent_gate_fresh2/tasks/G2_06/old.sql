select
    c.customer_id,
    c.customer_name,
    c.region
from customers c
where c.customer_id not in (
    select o.customer_id
    from orders o
    where o.status <> 'cancelled'
)
order by c.customer_id
