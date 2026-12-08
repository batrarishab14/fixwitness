select
    ot.owner_id,
    ot.won_amount,
    ot.won_count,
    ot.won_amount / sum(ot.won_amount) over () as share_of_total
from (
    select
        owner_id,
        sum(amount) as won_amount,
        count(*) as won_count
    from opportunity
    where is_won
    group by owner_id
) ot
order by ot.owner_id;
