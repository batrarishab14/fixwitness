select count(distinct customer_id) + coalesce(bool_or(customer_id is null), false)::integer as buyers
from orders
where status = 'paid'
