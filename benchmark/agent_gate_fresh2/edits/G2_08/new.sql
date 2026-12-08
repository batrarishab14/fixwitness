select
    region,
    rep_id,
    sale_date,
    amount,
    rank() over (partition by region order by amount desc) as amount_rank
from sales
qualify rank() over (partition by region order by amount desc) <= 2
order by region, amount_rank, rep_id
