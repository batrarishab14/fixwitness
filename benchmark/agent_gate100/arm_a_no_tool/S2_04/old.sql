select 'only_in_a' as side, * from (select * from orders except select * from orders_new) a
union all
select 'only_in_b' as side, * from (select * from orders_new except select * from orders) b
