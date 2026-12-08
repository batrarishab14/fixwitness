select
    coalesce(a.in_a, false) as in_a,
    coalesce(b.in_b, false) as in_b,
    count(*) as count,
    round(100.0 * count(*) / sum(count(*)) over (), 2) as percent_of_total
from (select distinct order_id, amount, true as in_a from orders_old) as a
full outer join (select distinct order_id, amount, true as in_b from orders_new) as b
    on a.order_id is not distinct from b.order_id
   and a.amount is not distinct from b.amount
group by 1, 2
order by in_a desc, in_b desc
