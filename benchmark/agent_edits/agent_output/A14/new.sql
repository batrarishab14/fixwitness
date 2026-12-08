select d, amt, sum(amt) over (order by d rows unbounded preceding) as running from t
