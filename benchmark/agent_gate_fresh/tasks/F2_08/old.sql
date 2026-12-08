with active_members as (
    select distinct source_relation, company_list_id, company_id
    from company_list_member
    where not coalesce(is_deleted, false)
    group by source_relation, company_list_id, company_id
),
member_counts as (
    select
        source_relation,
        company_list_id,
        count(distinct company_id) as total_companies
    from active_members
    group by 1, 2
)
select
    cl.company_list_id,
    cl.list_name,
    coalesce(mc.total_companies, 0) as total_companies
from company_list cl
left join member_counts mc
    on cl.company_list_id = mc.company_list_id
    and cl.source_relation = mc.source_relation
order by cl.company_list_id;
