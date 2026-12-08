select
    case
        when is_won then 'Won'
        when not is_won and is_closed then 'Lost'
        when not is_closed and lower(forecast_category) in ('pipeline', 'forecast', 'bestcase') then 'Pipeline'
        else 'Other'
    end as status,
    count(*) as opportunity_count,
    round(sum(amount)) as amount_total
from opportunity
group by 1
order by 1;
