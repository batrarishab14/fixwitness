select lower(country_code) as inconsistent_columns,
       count(distinct country_code) as set_count_case_insensitive
from customers
where country_code is not null
group by lower(country_code)
having count(distinct country_code) > 1
order by inconsistent_columns
