select 'orders_old' as relation_name, count(*) as total_records from orders_old
union all
select 'orders_new' as relation_name, count(*) as total_records from orders_new
