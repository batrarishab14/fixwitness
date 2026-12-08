select
    p.product_id,
    p.product_name,
    p.category,
    s.max_price,
    coalesce(s.sales_2024, 0) as sales_2024
from products p
left join (
    select
        product_id,
        max(unit_price) as max_price,
        count(*) filter (where sold_at >= date '2024-01-01') as sales_2024
    from sales_lines
    group by product_id
) as s
    on s.product_id = p.product_id
order by p.product_id
