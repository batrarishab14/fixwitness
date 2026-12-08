select model.unique_id,
       model.name,
       model.is_documented as is_described_model,
       count(col.column_name) as total_defined_columns,
       count(col.column_name) filter (where col.description is not null and trim(col.description) <> '') as total_described_columns
from models model
left join node_columns col on col.node_unique_id = model.unique_id
where model.access = 'public'
group by all
having not is_described_model
    or total_defined_columns = 0
    or total_described_columns < total_defined_columns
order by model.unique_id
