
with t as (select * from (values (1,'a',10),(1,'a',10),(2,'b',null),(3,'b',5),(3,'c',7)) v(id,cat,amt))
select 'dedup' as k, count(*)::varchar as v from ({{ dbt_utils.deduplicate('t', 'id', 'amt desc') }}) d
union all select 'dedup_ids', string_agg(id::varchar||':'||coalesce(amt::varchar,'N'), ',' order by id) from ({{ dbt_utils.deduplicate('t', 'id', 'amt desc nulls last') }}) d
union all select 'series', string_agg(generated_number::varchar, ',' order by generated_number) from ({{ dbt_utils.generate_series(5) }}) g
union all select 'spine_day', string_agg(date_day::varchar, ',' order by date_day) from ({{ dbt_utils.date_spine('day', "cast('2024-02-27' as date)", "cast('2024-03-02' as date)") }}) s
union all select 'spine_month', string_agg(date_month::varchar, ',' order by date_month) from ({{ dbt_utils.date_spine('month', "cast('2024-01-31' as date)", "cast('2024-05-01' as date)") }}) s
union all select 'spine_week', string_agg(date_week::varchar, ',' order by date_week) from ({{ dbt_utils.date_spine('week', "cast('2024-01-01' as date)", "cast('2024-02-05' as date)") }}) s
union all select 'spine_hour', string_agg(date_hour::varchar, ',' order by date_hour) from ({{ dbt_utils.date_spine('hour', "cast('2024-01-01 00:00:00' as timestamp)", "cast('2024-01-01 03:00:00' as timestamp)") }}) s
