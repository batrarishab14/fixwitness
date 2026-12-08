with base as (
    select * from ad_group_tmp
),
fields as (
    select
        source_relation,
        id,
        campaign_id,
        campaign_name,
        name as ad_group_name,
        status as ad_group_status,
        type as ad_group_type,
        updated_at,
        _fivetran_active
    from base
),
final as (
    select
        source_relation,
        cast(id as text) as ad_group_id,
        updated_at,
        ad_group_type,
        campaign_id,
        campaign_name,
        ad_group_name,
        ad_group_status,
        row_number() over (partition by id, source_relation order by updated_at desc) = 1 as is_most_recent_record
    from fields
    where coalesce(_fivetran_active, true)
)
select * from final
