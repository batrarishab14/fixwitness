select g, score, rank() over (partition by g order by score desc) as r from t
