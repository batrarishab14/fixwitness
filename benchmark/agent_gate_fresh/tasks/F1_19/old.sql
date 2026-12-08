with column_values as (
    select
        row_number() over (order by order_id, line_id) as row_index,
        order_id,
        line_id,
        sku
    from order_lines
    where 1 = 1
      and not (order_id is null and line_id is null and sku is null)
),

unpivot_columns as (
    select row_index, 'order_id' as column_name, md5(cast(order_id as text)) as column_value from column_values
    union all
    select row_index, 'line_id' as column_name, md5(cast(line_id as text)) as column_value from column_values
    union all
    select row_index, 'sku' as column_name, md5(cast(sku as text)) as column_value from column_values
),

validation_errors as (
    select row_index, count(distinct column_value) as column_values
    from unpivot_columns
    group by 1
    having count(distinct column_value) < 3
)

select * from validation_errors
order by row_index
