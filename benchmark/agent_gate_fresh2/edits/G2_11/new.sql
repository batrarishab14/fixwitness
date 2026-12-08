select
    customer_id,
    case
        when score >= 80 then 'high'
        when score >= 50 then 'medium'
        when score is not null then 'low'
        else 'unrated'
    end as score_band,
    case
        when plan = 'enterprise' or tenure_months > 24 then 'core'
        when plan is null then 'unknown'
        else 'standard'
    end as segment
from customer_scores
order by customer_id
