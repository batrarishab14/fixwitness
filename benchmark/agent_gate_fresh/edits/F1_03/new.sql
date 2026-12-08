with excluded_parents as (
    select parent_unique_id
    from edges
    where child_resource_type not in ('exposure', 'metric', 'saved_query')
),

leaf_edges as (
    select edges.parent_unique_id, edges.parent_name, edges.child_name
    from edges
    where edges.parent_resource_type = 'model'
      and edges.child_resource_type = 'model'
      -- anti-join written so it matches NOT IN NULL semantics exactly
      and not exists (select 1 from excluded_parents x
                      where x.parent_unique_id = edges.child_unique_id)
      and not exists (select 1 from excluded_parents x
                      where x.parent_unique_id is null)
      and (edges.child_unique_id is not null
           or not exists (select 1 from excluded_parents))
)

select parent_unique_id as unique_id,
       parent_name as name,
       list(child_name order by child_name) as leaf_children
from leaf_edges
group by all
having len(leaf_children) >= 3
