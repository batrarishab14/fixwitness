with recursive
threshold as (
    select 3 as min_distance
),

chains(origin_name, unique_id, name, resource_type, is_view, distance) as (
    select parent_name, child_unique_id, child_name, child_resource_type,
           child_materialized in ('view', 'ephemeral'), 1
    from edges
    where parent_materialized in ('view', 'ephemeral')

    union

    select chains.origin_name, edges.child_unique_id, edges.child_name, edges.child_resource_type,
           edges.child_materialized in ('view', 'ephemeral'), chains.distance + 1
    from chains
    join edges on edges.parent_unique_id = chains.unique_id and chains.is_view
)

select unique_id, name as child, origin_name as parent, max(distance) as distance
from chains, threshold
where resource_type = 'model'
  and distance > threshold.min_distance
group by all
order by distance desc, child
