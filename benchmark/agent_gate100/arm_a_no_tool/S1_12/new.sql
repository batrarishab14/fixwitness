select
    a.count_a,
    b.count_b,
    abs(a.count_a - b.count_b) as diff_count
from (select count(*) as count_a from orders_a) as a
cross join (select count(*) as count_b from orders_b) as b
