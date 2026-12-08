select
    unnest(['orders_old', 'orders_new']) as relation_name,
    unnest([(select count(*) from orders_old), (select count(*) from orders_new)]) as total_records
