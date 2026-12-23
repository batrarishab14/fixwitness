with sales as (

    select
        sku,
        sum(qty) as units_sold,
        sum(qty * unit_price) as revenue
    from {{ ref('stg_order_items') }}
    group by 1

)

select
    p.sku,
    p.product_name,
    p.category,
    p.price,
    sales.units_sold,
    sales.revenue
from {{ ref('stg_products') }} as p
left join sales
    on p.sku = sales.sku
