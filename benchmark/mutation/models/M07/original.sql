-- title: MRR by plan from the latest change record per customer
with latest as (
    select *,
           row_number() over (partition by customer_id order by updated_at desc, change_id desc) as rn
    from customer_changes
    where email is not null
      and lower(trim(email)) not like '%@test.com'
),
current as (
    select customer_id, lower(plan) as plan, seats from latest where rn = 1
)
select
    coalesce(c.plan, 'unknown') as plan,
    count(*) as customers,
    sum(c.seats) as seats,
    sum(c.seats * coalesce(p.price_cents, 0)) / 100.0 as mrr
from current c
left join plans p on p.plan = c.plan
group by 1
