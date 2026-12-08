with flagged as (
    select
        amount,
        coalesce(is_won is true, false) as won_flag,
        coalesce(is_won = false and is_closed = true, false) as lost_flag,
        coalesce(
            is_won is not true
            and is_closed = false
            and lower(forecast_category) in ('pipeline', 'forecast', 'bestcase'),
            false
        ) as pipeline_flag
    from opportunity
),
status_lookup as (
    select * from (values
        (true,  false, false, 'Won'),
        (false, true,  false, 'Lost'),
        (false, false, true,  'Pipeline'),
        (false, false, false, 'Other')
    ) as t(won_flag, lost_flag, pipeline_flag, status)
)
select
    l.status,
    count(*) as opportunity_count,
    round(sum(f.amount)) as amount_total
from flagged f
join status_lookup l
    on l.won_flag = f.won_flag
    and l.lost_flag = f.lost_flag
    and l.pipeline_flag = f.pipeline_flag
group by 1
order by 1;
