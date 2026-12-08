select customer_id, email from customer
except
select c.customer_id, c.email
from customer c
join subscription s on s.customer_id = c.customer_id
where s.status = 'active'
order by customer_id;
