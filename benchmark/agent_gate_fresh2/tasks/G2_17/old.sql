select
    p.product_id,
    p.product_name,
    p.category,
    (
        select max(s.unit_price)
        from sales_lines s
        where s.product_id = p.product_id
    ) as max_price,
    (
        select count(*)
        from sales_lines s
        where s.product_id = p.product_id
            and s.sold_at >= date '2024-01-01'
    ) as sales_2024
from products p
order by p.product_id
