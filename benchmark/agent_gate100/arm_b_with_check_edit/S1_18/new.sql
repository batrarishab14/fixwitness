with keyed as (
    select a.order_id is not null as in_a, b.order_id is not null as in_b
    from (select distinct * from orders_old) as a
    full outer join (select distinct * from orders_new) as b on a.order_id = b.order_id
),
summary_stats as (
    select in_a, in_b, count(*) as count from keyed group by 1, 2
),
final as (
    select *, round(100.0 * count / sum(count) over (), 2) as percent_of_total
    from summary_stats
    order by in_a desc, in_b desc
)
select * from final
