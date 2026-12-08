select
    d.owner_id,
    d.pipeline_id,
    count(d.deal_id) as deal_count,
    sum(d.amount) as amount_total,
    sum(coalesce(dc.contact_count, 0)) as contacts_across_deals
from deal d
left join (
    select deal_id, count(distinct contact_id) as contact_count
    from deal_contact
    group by deal_id
) dc on dc.deal_id = d.deal_id
group by d.owner_id, d.pipeline_id
order by d.owner_id, d.pipeline_id;
