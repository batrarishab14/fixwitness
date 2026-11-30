-- rewrite: QUALIFY and a scalar subquery for the price
select
    coalesce(plan, 'unknown') as plan,
    count(*) as customers,
    sum(seats) as seats,
    sum(seats * coalesce((select price_cents from plans where plans.plan = t.plan), 0)) / 100.0 as mrr
from (
    select customer_id, lower(plan) as plan, seats
    from customer_changes
    where email is not null and lower(trim(email)) not like '%@test.com'
    qualify row_number() over (partition by customer_id order by updated_at desc, change_id desc) = 1
) t
group by 1
