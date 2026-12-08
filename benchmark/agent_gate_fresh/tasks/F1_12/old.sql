select unique_id,
       name,
       model_type,
       case model_type
           when 'staging' then 'stg_'
           when 'intermediate' then 'int_'
           when 'marts' then 'fct_, dim_'
           else 'none configured'
       end as appropriate_prefixes,
       original_file_path
from models
where prefix_model_type is null
  and not is_time_spine
order by model_type, name
