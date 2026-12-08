select distinct
    c.customer_id,
    c.name,
    c.country
from customers c
join orders o on o.customer_id = c.customer_id
join order_items oi on oi.order_id = o.order_id
where oi.category = 'electronics'
    or oi.category = 'books'
order by c.customer_id
