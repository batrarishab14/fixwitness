select
    extract(year from created_at) * 100 + extract(month from created_at) as year_month,
    count(*) as charge_count,
    count(distinct customer_id) as paying_customers,
    sum(case when status = 'succeeded' then amount else 0 end) as succeeded_amount
from charge
where created_at >= timestamp '2026-01-01 00:00:00'
group by 1
order by 1;
