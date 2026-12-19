select
    region,
    sale_date,
    count(sale_id) as sale_count,
    sum(amount_usd) as daily_sales_usd
from {{ ref('stg') }}
group by region, sale_date
having region = 'EMEA'
