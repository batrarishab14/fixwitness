select (select count(*) from t where status = 'paid') as paid, (select count(*) from t where status <> 'paid') as other
