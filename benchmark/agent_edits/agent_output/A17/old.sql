select cast(ts as date) as d, count(*) as n, sum(v) as s from t group by cast(ts as date)
