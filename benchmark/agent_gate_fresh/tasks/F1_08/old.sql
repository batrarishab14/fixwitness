with described as (
    select unique_id, package_name, source_name, original_file_path, source_description
    from sources
)

select min(unique_id) as unique_id,
       source_name,
       any_value(original_file_path) as original_file_path
from described
where not (source_description is not null and trim(source_description) <> '')
group by package_name, source_name
order by source_name
