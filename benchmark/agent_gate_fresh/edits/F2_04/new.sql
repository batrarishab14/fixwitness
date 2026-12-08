with all_engagements as (
    select source_relation, engagement_id, occurred_at, 'CALL' as engagement_type from engagement_call
    union all
    select source_relation, engagement_id, occurred_at, 'EMAIL' as engagement_type from engagement_email
),
joined as (
    select
        ed.source_relation,
        ed.deal_id,
        cast(date_trunc('day', ae.occurred_at) as date) as date_day,
        ae.engagement_type
    from all_engagements ae
    join engagement_deal ed
        on ae.engagement_id = ed.engagement_id
        and ae.source_relation = ed.source_relation
    where ae.occurred_at is not null
)
select
    source_relation,
    deal_id,
    date_day,
    count(case when engagement_type = 'CALL' then 1 end) as count_engagement_calls,
    count(case when engagement_type = 'EMAIL' then 1 end) as count_engagement_emails
from joined
group by 1, 2, 3
order by 1, 2, 3;
