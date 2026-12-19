select
    sale_date,
    sum(sale_count) as emea_sales_count,
    sum(daily_sales_usd) as emea_revenue_usd
from {{ ref('int') }}
group by sale_date
