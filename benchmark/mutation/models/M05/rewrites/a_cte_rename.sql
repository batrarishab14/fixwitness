-- rewrite: qualify-style filter in a subquery, columns renamed inside
select category, product_id, name, revenue, rk as rank_in_category
from (
    select
        lower(coalesce(category, 'uncategorised')) as category,
        product_id, name, total as revenue,
        row_number() over (partition by lower(coalesce(category, 'uncategorised')) order by total desc, product_id asc) as rk
    from (
        select p.category, p.product_id, p.name, sum(s.unit_price * s.qty) as total
        from products p inner join sales s using (product_id)
        group by p.category, p.product_id, p.name
    ) agg
) q
where rk < 4
