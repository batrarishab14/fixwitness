select customer_id from orders where status = 'completed'
intersect
select customer_id from customers where country = 'US'
