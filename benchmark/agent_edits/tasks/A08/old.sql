select k, ts, v from (select k, ts, v, row_number() over (partition by k order by ts desc) as rn from t) where rn = 1
