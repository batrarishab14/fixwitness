select
    ed.source_relation,
    ed.deal_id,
    cast(date_trunc('day', e.occurred_at) as date) as date_day,
    count(case when e.engagement_type = 'NOTE' then 1 end) as count_engagement_notes,
    count(case when e.engagement_type = 'CALL' then 1 end) as count_engagement_calls,
    count(case when e.engagement_type = 'EMAIL' then 1 end) as count_engagement_emails,
    count(*) as total_engagements
from engagement e
join engagement_deal ed
    on e.engagement_id = ed.engagement_id
    and e.source_relation = ed.source_relation
group by ed.source_relation, ed.deal_id, cast(date_trunc('day', e.occurred_at) as date)
having ed.deal_id is not null
    and count(*) > 0
order by 1, 2, 3;
