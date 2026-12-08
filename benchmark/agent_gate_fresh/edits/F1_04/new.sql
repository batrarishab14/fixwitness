with upstream_edges as (
    select *,
           count(*) over (partition by parent_unique_id) as parent_edge_count
    from edges
    where parent_resource_type not in ('exposure', 'metric')
      and child_resource_type not in ('exposure', 'metric')
)

select b.parent_unique_id as unique_id,
       a_b.parent_name as parent,
       b.parent_name as parent_and_child,
       b.child_name as child
from upstream_edges a_b
join upstream_edges b on b.parent_unique_id = a_b.child_unique_id
join upstream_edges a_c on a_c.parent_unique_id = a_b.parent_unique_id
                       and a_c.child_unique_id = b.child_unique_id
where b.parent_edge_count = 1
order by unique_id, child
