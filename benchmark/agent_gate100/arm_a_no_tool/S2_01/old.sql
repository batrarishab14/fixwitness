select * from (
  select *, row_number() over (partition by customer_id order by order_date desc) as rn
  from orders
) t
where t.rn = 1
