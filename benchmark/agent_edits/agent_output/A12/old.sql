select g, avg_v from (select g, avg(v) as avg_v from t group by g) q where avg_v is not null
