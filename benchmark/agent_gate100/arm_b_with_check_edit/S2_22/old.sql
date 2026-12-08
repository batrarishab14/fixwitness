select order_id, customer_id, amount from (
  select *, row_number() over (partition by customer_id order by amount desc) as rn
  from orders
) x
where rn <= 3
