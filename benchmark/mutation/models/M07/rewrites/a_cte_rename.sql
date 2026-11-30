-- rewrite: same window logic, filters reordered, CTEs renamed
with cleaned as (
    select customer_id, change_id, updated_at, lower(plan) as plan, seats
    from customer_changes
    where lower(trim(email)) not like '%@test.com' and email is not null
),
ranked as (
    select customer_id, plan, seats,
           row_number() over (partition by customer_id order by updated_at desc, change_id desc) as r
    from cleaned
)
select coalesce(ranked.plan, 'unknown') as plan,
       count(*) as customers,
       sum(seats) as seats,
       sum(seats * coalesce(plans.price_cents, 0)) / 100.0 as mrr
from ranked
left join plans on plans.plan = ranked.plan
where r = 1
group by 1
