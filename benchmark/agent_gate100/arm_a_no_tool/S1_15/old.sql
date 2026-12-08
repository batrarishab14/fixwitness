select id, cast('temp' as text) as metric, cast(temp as text) as value from readings
union all
select id, cast('humidity' as text) as metric, cast(humidity as text) as value from readings
union all
select id, cast('pressure' as text) as metric, cast(pressure as text) as value from readings
