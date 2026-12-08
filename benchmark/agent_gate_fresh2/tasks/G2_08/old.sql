with ranked as (
    select
        rep_id,
        region,
        sale_date,
        amount,
        rank() over (partition by region order by amount desc) as amount_rank
    from sales
)
select
    region,
    rep_id,
    sale_date,
    amount,
    amount_rank
from ranked
where amount_rank <= 2
order by region, amount_rank, rep_id
