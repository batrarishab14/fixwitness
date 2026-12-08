with left_table as (
  select customer_id as id from orders where customer_id is not null and status <> 'cancelled'
),
right_table as (
  select customer_id as id from customers where country is not null
),
exceptions as (
  select left_table.id as id
  from left_table
  where not exists (select 1 from right_table where right_table.id = left_table.id)
)
select * from exceptions
