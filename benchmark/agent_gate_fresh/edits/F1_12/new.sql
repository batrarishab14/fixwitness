select unique_id,
       name,
       model_type,
       coalesce(
           map(['staging', 'intermediate', 'marts'], ['stg_', 'int_', 'fct_, dim_'])[model_type],
           'none configured'
       ) as appropriate_prefixes,
       original_file_path
from models
where prefix_model_type is null
  and not is_time_spine
order by model_type, name
