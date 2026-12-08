with x as (select id, id - row_number() over (order by id) as grp from seq)
select min(id) as start_id, max(id) as end_id, count(*) as n from x group by grp order by start_id
