select gap_start from (select id + 1 as gap_start, lead(id) over (order by id) as nxt from seq) t where nxt > gap_start
