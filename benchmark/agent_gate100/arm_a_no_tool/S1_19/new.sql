with counts as (
    select
        (select count(*) from orders_old) as orders_old_count,
        (select count(*) from orders_new) as orders_new_count
)
select
    unnest(['orders_old', 'orders_new']) as relation_name,
    unnest([orders_old_count, orders_new_count]) as total_records
from counts
