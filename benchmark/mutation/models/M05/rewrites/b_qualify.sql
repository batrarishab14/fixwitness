-- rewrite: DuckDB QUALIFY instead of an outer filter
select
    lower(coalesce(p.category, 'uncategorised')) as category,
    p.product_id,
    p.name,
    sum(s.qty * s.unit_price) as revenue,
    row_number() over (partition by lower(coalesce(p.category, 'uncategorised'))
                       order by sum(s.qty * s.unit_price) desc, p.product_id) as rank_in_category
from sales s
join products p on p.product_id = s.product_id
group by 1, 2, 3
qualify rank_in_category <= 3
