with left_table as (
  select customer_id as id from orders where customer_id is not null and status <> 'cancelled'
),
right_table as (
  select customer_id as id from customers where country is not null
),
exceptions as (
  select left_table.id as id
  from left_table
  left join right_table on left_table.id = right_table.id
  where right_table.id is null
)
select * from exceptions
