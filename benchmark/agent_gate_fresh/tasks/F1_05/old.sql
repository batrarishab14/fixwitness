with relations as (
    select unique_id, full_name, database_name, schema_name, identifier, name
    from sources
    where enabled
)

select unique_id,
       full_name as source_name,
       lower(concat_ws('.', database_name, schema_name, coalesce(identifier, name))) as source_relation
from relations
qualify count(*) over (partition by source_relation) > 1
order by source_relation, unique_id
