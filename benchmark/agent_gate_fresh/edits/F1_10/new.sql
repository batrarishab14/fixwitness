select child_unique_id as unique_id,
       child_name as name,
       list(parent_name order by parent_name) as source_parents
from edges
where parent_resource_type = 'source'
  and child_resource_type in ('model', 'snapshot')
group by child_unique_id, child_name
having count(distinct parent_unique_id) > 1
order by name, unique_id
