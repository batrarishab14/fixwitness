with windowed as (
  select order_id, lag(order_id) over (order by order_id) as previous_order_id
  from orders
)
select * from windowed
where order_id <> previous_order_id + 1
