select s.id + 1 as gap_start from seq s
where not exists (select 1 from seq s2 where s2.id = s.id + 1)
 and s.id < (select max(id) from seq)
