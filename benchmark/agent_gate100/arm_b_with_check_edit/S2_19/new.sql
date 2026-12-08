select customer_id from orders where amount > 100
union all
select customer_id from customers where created_at >= timestamp '2024-01-01'
