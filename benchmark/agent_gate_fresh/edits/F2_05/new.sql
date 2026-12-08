with campaigns as (
    select * from email_campaign where source_relation is not null
),
sends as (
    select * from email_send where delivered is not null
),
send_totals as (
    select
        email_campaign_id,
        source_relation,
        sum(delivered) as total_delivered,
        count(distinct case when opened > 0 then email_send_id end) as total_unique_opened,
        sum(clicked) as total_clicked,
        count(distinct case when bounced > 0 then email_send_id end) as total_unique_bounced
    from sends
    group by 1, 2
)
select
    c.email_campaign_id,
    c.campaign_name,
    coalesce(m.total_delivered, 0) as total_delivered,
    coalesce(m.total_unique_opened, 0) as total_unique_opened,
    coalesce(m.total_clicked, 0) as total_clicked,
    coalesce(m.total_unique_bounced, 0) as total_unique_bounced
from campaigns c
left join send_totals m
    on c.email_campaign_id = m.email_campaign_id
    and c.source_relation = m.source_relation
order by c.email_campaign_id;
