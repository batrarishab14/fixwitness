select e.child_unique_id as unique_id,
       coalesce(m.name, e.child_name) as name,
       count(distinct e.parent_unique_id) as parent_count,
       coalesce(m.materialized, 'unknown') as materialized
from edges e
left join models m on m.unique_id = e.child_unique_id
where e.child_resource_type = 'model'
group by e.child_unique_id, coalesce(m.name, e.child_name), coalesce(m.materialized, 'unknown')
having count(distinct e.parent_unique_id) >= 4
order by parent_count desc, unique_id
