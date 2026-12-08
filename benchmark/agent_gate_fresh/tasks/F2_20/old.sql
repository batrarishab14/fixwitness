with owner_totals as (
    select
        owner_id,
        sum(amount) as won_amount,
        count(*) as won_count
    from opportunity
    where is_won
    group by owner_id
),
grand as (
    select sum(won_amount) as grand_total
    from owner_totals
)
select
    ot.owner_id,
    ot.won_amount,
    ot.won_count,
    ot.won_amount / (select grand_total from grand) as share_of_total
from owner_totals ot
order by ot.owner_id;
