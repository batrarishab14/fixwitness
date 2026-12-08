with edges as (select * from edges)

select parent_unique_id as unique_id, parent_name as name, list(child_name order by child_name) as leaf_children
from edges
where parent_resource_type = 'model'
  and child_resource_type = 'model'
  and child_unique_id not in (select parent_unique_id from edges
                            where child_resource_type not in ('exposure', 'metric', 'saved_query'))
group by all
having len(leaf_children) >= 3
