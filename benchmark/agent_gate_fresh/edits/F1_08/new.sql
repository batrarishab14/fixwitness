select min(unique_id) as unique_id,
       source_name,
       any_value(original_file_path) as original_file_path
from sources
where source_description is null
   or trim(source_description) = ''
group by package_name, source_name
order by source_name
