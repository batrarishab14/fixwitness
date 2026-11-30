-- title: top 3 products per category by revenue (ties broken by product id)
with revenue as (
    select
        lower(coalesce(p.category, 'uncategorised')) as category,
        p.product_id,
        p.name,
        sum(s.qty * s.unit_price) as revenue
    from sales s
    join products p on p.product_id = s.product_id
    group by 1, 2, 3
),
ranked as (
    select *,
           row_number() over (partition by category order by revenue desc, product_id) as rn
    from revenue
)
select category, product_id, name, revenue, rn as rank_in_category
from ranked
where rn <= 3
