select g, avg(v) as avg_v from t group by g having avg(v) is not null
