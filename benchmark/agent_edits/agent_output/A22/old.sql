select id, v from t where v = (select max(v) from t)
