with source_edges as (
    select child_unique_id, child_name, parent_name, parent_unique_id
    from edges
    where parent_resource_type = 'source'
      and child_resource_type in ('model', 'snapshot')
),

joined_sources as (
    select child_unique_id as unique_id,
           child_name as name,
           list(parent_name order by parent_name) as source_parents,
           count(distinct parent_unique_id) as source_count
    from source_edges
    group by all
)

select unique_id, name, source_parents
from joined_sources
where source_count > 1
order by name, unique_id
