select s.id + 1 as gap_start
from seq s
join (
  select id, lead(id) over (order by id) as nxt, max(id) over () as mx
  from (select distinct id from seq) d
) g on g.id = s.id
where g.id < g.mx and g.nxt is distinct from g.id + 1
