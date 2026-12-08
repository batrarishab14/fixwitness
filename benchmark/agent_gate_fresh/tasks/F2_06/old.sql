with pivot_out as (
    select
        source_relation,
        date_day,
        deal_id,
        max(case when lower(field_name) = 'amount' then new_value end) as amount,
        max(case when lower(field_name) = 'pipeline_stage_id' then new_value end) as pipeline_stage_id,
        max(case when lower(field_name) = 'owner_id' then new_value end) as owner_id,
        max(case when lower(field_name) = 'deal_pipeline_id' then new_value end) as deal_pipeline_id
    from daily_deal_history
    group by 1, 2, 3
)
select
    source_relation || '-' || cast(date_day as text) || '-' || cast(deal_id as text) as surrogate_id,
    p.source_relation,
    p.date_day,
    p.deal_id,
    p.amount,
    p.pipeline_stage_id,
    p.owner_id,
    p.deal_pipeline_id
from pivot_out p
order by surrogate_id;
