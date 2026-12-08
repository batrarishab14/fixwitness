with base as (
    select * from ad_tmp
),
final as (
    select
        source_relation,
        cast(ad_group_id as text) as ad_group_id,
        id as ad_id,
        name as ad_name,
        updated_at,
        type as ad_type,
        status as ad_status,
        display_url,
        final_urls as source_final_urls,
        replace(replace(final_urls, '[', ''), ']', '') as final_urls,
        row_number() over (partition by id, ad_group_id, source_relation order by updated_at desc) = 1 as is_most_recent_record
    from base
    where coalesce(_fivetran_active, true)
),
url_split as (
    select
        *,
        split_part(final_urls, ',', 1) as final_url
    from final
),
url_fields as (
    select
        *,
        split_part(final_url, '?', 1) as base_url,
        case
            when final_url like '%utm_source=%'
            then split_part(split_part(final_url, 'utm_source=', 2), '&', 1)
        end as utm_source,
        '/' || split_part(split_part(final_url, '://', 2), '/', 2) as url_path,
        split_part(split_part(final_url, '://', 2), '/', 1) as url_host
    from url_split
)
select * from url_fields
