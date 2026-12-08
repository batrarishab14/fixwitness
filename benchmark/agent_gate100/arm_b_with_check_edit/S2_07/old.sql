select id, 'a' as field_name, a as value from t
union all
select id, 'b' as field_name, b as value from t
union all
select id, 'c' as field_name, c as value from t
