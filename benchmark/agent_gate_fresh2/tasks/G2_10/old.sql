select
    coalesce(region, 'unknown') as region_label,
    count(*) as sale_rows,
    count(distinct store_id) as stores,
    sum(case when returned then 0 else net_amount end) as kept_amount,
    sum(net_amount) as gross_amount
from store_sales
where sale_date >= date '2024-01-01'
group by coalesce(region, 'unknown')
order by region_label
