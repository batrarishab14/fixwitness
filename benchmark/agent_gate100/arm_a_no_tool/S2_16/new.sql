with previous as (
  select a.order_id, max(b.order_id) as previous_order_id
  from orders a
  join orders b on b.order_id < a.order_id
  group by a.order_id
)
select * from previous
where order_id <> previous_order_id + 1
