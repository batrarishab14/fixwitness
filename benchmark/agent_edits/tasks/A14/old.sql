select d, amt, sum(amt) over (order by d rows between unbounded preceding and current row) as running from t
