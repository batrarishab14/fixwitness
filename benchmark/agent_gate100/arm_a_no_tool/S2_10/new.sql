select id, num / nullif(den, 0) as ratio from t
