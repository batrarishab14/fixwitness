with recursive
staging_ancestors(staging_unique_id, ancestor_unique_id) as (
    select child_unique_id, parent_unique_id from edges where child_model_type = 'staging'
    union
    select staging_ancestors.staging_unique_id, edges.parent_unique_id
    from staging_ancestors
    join edges on edges.child_unique_id = staging_ancestors.ancestor_unique_id
)

select distinct models.unique_id, models.name, models.model_type,
       models.original_file_path as current_file_path,
       'models/staging/' || source.source_name || '/' || models.file_name as change_file_path_to
from models
join staging_ancestors on staging_ancestors.staging_unique_id = models.unique_id
join sources source on source.unique_id = staging_ancestors.ancestor_unique_id
where models.directory_path not like '%' || source.source_name || '%'
  and not models.is_time_spine

union all

select unique_id, name, model_type, original_file_path,
       'models/.../'
           || case model_type
               when 'staging' then 'staging'
               when 'intermediate' then 'intermediate'
               when 'marts' then 'marts'
               else '<no folder configured for ' || model_type || '>'
              end
           || '/.../' || file_name
from models
where model_type != folder_model_type
  and not is_time_spine
order by unique_id
