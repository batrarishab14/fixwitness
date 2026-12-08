select o.id, c.region
from orders o
left join (
    select customer, any_value(region) as region
    from customers
    group by customer
) c on c.customer = o.customer
