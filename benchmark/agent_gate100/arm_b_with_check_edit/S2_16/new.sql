with d as (select distinct order_id as v from orders),
prev as (
  select a.v, max(b.v) as u
  from d a left join d b on b.v < a.v
  group by a.v
),
ties as (
  select order_id as v, count(*) - 1 as extra
  from orders
  where order_id is not null
  group by order_id
  having count(*) > 1
)
select v as order_id, u as previous_order_id
from prev
where u is not null and v <> u + 1
union all
select t.v, t.v
from ties t cross join unnest(range(t.extra)) as x(i)
